---
file_format: mystnb
kernelspec:
  name: python3
---

# Units

## Overview

Wetterdienst offers conversion of units based on the parameter type and a number of predefined units. 

The default units per each unit type are shown below:

```{code-cell}
---
mystnb:
  number_source_lines: true
---
from wetterdienst.model.unit import UnitConverter

unit_converter = UnitConverter()
unit_converter.targets
```

All available units per each unit type:

```{code-cell}
---
mystnb:
  number_source_lines: true
---
from wetterdienst.model.unit import UnitConverter

unit_converter = UnitConverter()
unit_converter.units
```

Not all of those can be asked for. A few exist so that a provider can declare the unit its source
publishes in and have the conversion happen -- `millimeter_per_second` is what BUFR gives a
precipitation rate as -- and converting *to* one of them would round the value away, so they are
refused as a target. They are named per unit type, a unit name not being unique to one:

```{code-cell}
---
mystnb:
  number_source_lines: true
---
from wetterdienst.model.unit import UnitConverter

unit_converter = UnitConverter()
unit_converter.source_only_units
```

A temperature difference -- the expected error of a forecast temperature, say -- is not a temperature. A reading
carries an offset (0 K is -273.15 °C), a difference does not: an error of 2 K is 2 K, and calling it -271.15 °C is
wrong. Such parameters have the unit type `temperature_difference`, which has the one unit `degree_kelvin` (`K`)
and so one target: they are returned in kelvin, whatever the target of `temperature` is, and any other target is
refused. The parameters of the type are those `glossary` lists for `unit_type="temperature_difference"`.

Quantities that are not the same are not under one target. How long something lasted -- sunshine, precipitation, a
wet leaf -- is a `duration` and is returned in hours; a wave period or the offset of solar time is a `time` and stays
in seconds. A sum of daily snow depths is a depth times days, no length: its unit type `length_day` has the one unit
`centimeter_day` (`cm·d`) and, like `temperature_difference`, no target moves it. A film of water on a road is a
`length_tiny` (the units of a length, `millimeter` by default); snow, ice and frozen ground are `length_short`
(`centimeter`), water levels and waves `length_medium` (`meter`).

The `unit` that `coverage` (`discover()`) gives a parameter is this target of its unit type: the unit of its values
for a request that passes no options, as `glossary` lists it, with the environment's `WD_TS_UNIT_TARGETS` and
`WD_TS_CONVERT_UNITS` applied as `values` applies them. The unit the provider publishes the parameter in is
`unit_source`, and what the values come in with `convert_units=False`; it is there only where it differs from `unit`
(absent: the same). `coverage` takes no options, so it does not follow the `unit_targets` of a request below.

To set a different unit, you can use the `unit_targets` option of the request (`Options`). The following example
shows how to convert the temperature to Fahrenheit:

```{code-cell}
---
mystnb:
  number_source_lines: true
---
from wetterdienst import Options
from wetterdienst.provider.dwd.observation import DwdObservationRequest

options = Options(unit_targets={"temperature": "degree_fahrenheit"})
request = DwdObservationRequest(
    parameters=[("daily", "kl", "temperature_air_mean_2m")],
    options=options
)
stations = request.filter_by_station_id(station_id="1048")
values = stations.values().all()
df = values.df
df
```

A quantity that does not exist, or a unit the quantity does not have, is refused before anything is fetched, and the
error names every such entry of `unit_targets`, not the first, with the units of its quantity (a `ValidationError` of
`Options`, a 400 of the REST API, a usage error of the command). The quantity of a parameter is its `unit_type` in
`glossary`.