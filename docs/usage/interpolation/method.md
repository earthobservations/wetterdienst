# How an estimate is made

Which stations `interpolate` and `summarize` use, how they are weighted, and what the search radius, the height of
the point and dry stations change.

## Which stations are used

Stations count out to [the search radius](../interpolation.md#the-search-radius), and at a timestamp a station needs a
reading there to count at it.

**Interpolation** blends, at each timestamp, the stations that surround the point and have a value then, with
[natural neighbour weights](https://en.wikipedia.org/wiki/Natural_neighbor_interpolation) (Sibson's). Think of the
map as divided into the parts that are nearest to each station. Added to it as one more station, the point would get a
part of its own, taken from the stations around it. Each station's weight is the share of that part it gave up:

- The stations that give a share are the *natural neighbours* of the point: three or more, often five or six. A
  station behind them has no weight, however close it is.
- Stations have to surround the point. Three are enough. On the line between two stations of the edge, those two are
  blended.
- The value changes continuously with the point: a station gains or loses weight gradually.
- A station without a reading at a timestamp is left out at that timestamp, and its share goes to its neighbours.
- Which stations have a weight depends on their positions and readings alone, not on the order they are read in or on
  the window you ask for.

A station is only weighed for the times the station list dates it, with the `station_end_tolerance_days` allowance at its
end, unless the list gives no dates, the data is a forecast, or the provider is ECCC, whose list dates do not tell. A station nearer than 1 km
(`estimate_nearby_radius`) that has a value answers alone.

Only the stations with a weight, and those that come in where one of them has a gap, are read. For KNMI and AEMET,
whose requests are limited, each timestamp weighs at most
the 12 nearest stations listed for it. So a point those 12 do not surround is not answered there.

**Summary** reads the stations nearest first and takes, at each timestamp, the value of the nearest one that has one. It
stops reading once every
timestamp has a value.

While one is missing it reads as many stations as below, and further only while the station
list's dates, end dates with the `station_end_tolerance_days` allowance, say that one may have it. It does not read on
for the future, for unpublished recent values, or for `subdaily` times of day that no value read has.

Forecasts, ECCC, networks whose station list gives no dates, KNMI and AEMET (limited requests) read no further than
below.

An example: in February 2009 the station nearest to 50.0° N, 8.9° E has no reading for two weeks, and the summary takes the next one.

<!-- live-estimate summary -->

Daily mean air temperature at 50.0° N, 8.9° E:

| Station | Distance | Height | 10 Feb 2009 | In the summary |
| --- | --- | --- | --- | --- |
| Kahl/Main | 9.8 km | 108 m | no value | not taken |
| Schaafheim-Schlierbach | 10.2 km | 155 m | 4.6 °C | taken |
| Offenbach-Wetterpark | 12.9 km | 119 m | 4.0 °C | not taken |
| Darmstadt | 20.7 km | 162 m | 5.1 °C | not taken |
| Frankfurt/Main-Westend | 21.7 km | 121 m | 3.9 °C | not taken |
| **Summary** | | | **4.6 °C** | |

Source: Deutscher Wetterdienst, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

<!-- /live-estimate -->

<details>
<summary>How many stations a summary reads</summary>

These counts hold for a summary while a value is missing. Once four stations have values, a further one is read as a
matter of course if it adds at least 10 % more timestamps with four values. Three more that add less are read as well.
No option moves these counts.

</details>

## Rain and new snow

Precipitation amounts, intensities and durations, and new snow, are zero when nothing fell. For these, an
interpolation also blends "something fell" (1) or "nothing fell" (0) with the same weights, and answers 0 where that
is below a share:

- **0.3** for values finer than daily: `1_minute` to `hourly`, `6_hours` and `subdaily`.
- **0.5** for `daily`, `monthly` and `annual` values, and for a total of 24 hours or several days in a finer dataset
  (a name ending in `_last_24h` or `_multiday`).

A station that answers alone is taken as it is. Totals of different lengths in one dataset are each judged on their own,
so where the wet stations carry between 30 % and 50 % of the weight, `_last_24h` is 0 while `_last_12h` or `_last_1h`
beside it is not.

### Why two shares

Where the value is set to 0, what the wet stations recorded is dropped. Over a short time rain is often local, so this
happens often, and a high share loses rain. Over a day it matters little.

Measured by leaving out one DWD station at a time, all of Germany, December 2025 to November 2026:

| Values (points) | Totals, 0.5 | Totals, 0.3 | Wet but dry, 0.5 | Wet but dry, 0.3 | Mean error, 0.5 | Mean error, 0.3 |
| --- | --- | --- | --- | --- | --- | --- |
| 10 minutes (364) | -14.0 % | -4.3 % | 21 % | 30 % | 0.0080 mm | 0.0086 mm |
| hourly (809) | -8.4 % | -2.5 % | 12 % | 17 % | 0.0347 mm | 0.0364 mm |
| 6 hours (1,238) | -2.8 % | -0.9 % | 9 % | 12 % | 0.157 mm | 0.160 mm |
| daily (2,187) | -0.9 % | -0.3 % | 7 % | 9 % | 0.495 mm | 0.499 mm |

"Totals" is the sum of the estimates against the sum of the readings. "Wet but dry" is the share of the values
estimated as wet (0.01 mm at 10 minutes, else 0.1 mm) where the station recorded less.

So 0.3 gives back most of the rain at short times. The price is a slightly larger error of single values, and more
light drizzle: hours with any amount above 0 are 23 % more than measured (4 % fewer with 0.5). Daily values keep 0.5,
where little would be gained.

No share changes how low heavy rain comes out. The wettest 1 % of the hours were about 25 % too low. 1, 5 and
15 minutes, forecasts, new snow and countries other than Germany were not measured.

### Daily values

Measured by leaving out one DWD station at a time (`daily/precipitation_more`, 2018 to 2020, 88 stations around
Berlin, in the Harz and around Garmisch, 95,099 station days). Mean error in mm a day:

| Method | Mean error | Days with rain |
| --- | --- | --- |
| measured | | 45.0 % |
| the library | 0.68 | 45.1 % |
| without the zero rule | 0.69 | 55.3 % |
| nearest station | 0.85 | 45.6 % |

By region, the library's error was 0.37 around Berlin, 0.65 in the Harz and 1.04 around Garmisch.

The totals over the period were 0.5 % higher than measured. Precipitation depends on the terrain, and the library does
not adjust for it.

Scaling the amounts by long-term averages lowered the error by some 0.04 mm (tried with the method
before 0.211.0), but that test used the left-out station's own average, which a point without a station does not
have, so the real gain would be smaller
([#5154](https://github.com/earthobservations/wetterdienst/issues/5154)). That test was made for daily values only.

## The radius and the resolution

Rain differs most over short times: a sum of ten minutes changes within a few kilometres, a daily one far less. So the
radius for precipitation, new snow and visibility is multiplied by a factor of the resolution. The summarized codes and day
counts of these (`weather_significant*`, `precipitation_form`, `visibility_index` and others) use the same radius:

| Resolution | Factor | Radius |
| --- | --- | --- |
| minutes (`1_minute` to `15_minutes`) | 0.75 | 15 km |
| `hourly` | 1.0 | 20 km |
| `6_hours`, `subdaily` | 1.5 | 30 km |
| `daily`, `monthly`, `annual` | 2.0 | 40 km |

`estimate_radius_patchy` is the radius that is multiplied. The other one,
`estimate_radius_smooth` (40 km), is the same at every resolution. A distance given for one parameter in
`estimate_radius` is used as it is. The factors are `estimate_radius_factors`, set in Python or
the environment only:

```python
from wetterdienst import Options

options = Options(
    estimate_radius_factors={"10_minutes": 1.0}
)
options.estimate_radius_for(
    "precipitation_amount",
    "10_minutes",
)
# 20.0
```

Raising `estimate_radius_patchy` moves every resolution with it. In a sparse network, 15 km may not reach
three stations.

A key of `estimate_radius` must be a parameter name, and a distance must not be negative. A radius for a
parameter that neither estimate covers is a warning. A name renamed in one dataset only (`wind_speed`, which is
`wind_speed_mean_last_10min` in some hourly data) is still a key for the datasets that keep it, so use the new name for
the renamed parameter.

## Height and pressure

With the height of the point, a reading of a quantity that falls with height (29
parameters: air temperature, the dew points and the pressures at station height) is brought to it before it is
blended or taken:

- **Air temperature** at 2 m by 0.65 K per 100 m, **dew point** by about 0.2 K per 100 m.
- **Pressure at station height** (`pressure_air_site` and its `_mean`, `_max`, `_min`) by the ratio the
  [standard atmosphere](https://en.wikipedia.org/wiki/International_Standard_Atmosphere) has at the two heights (the
  barometric formula). No temperature is read for it.

Nothing else is corrected: not temperatures at 5 or 10 cm or in the ground, not pressure reduced to sea level, not
vapour pressure. The answer says what was done in `metadata.request.elevation` and `elevation_corrected`.

A station of unknown height is left out for these quantities. So is a `noaa/ghcn` station listed at 0.0, which GHCN
writes for an unknown height. If that leaves a parameter with no station, and nothing else in the request can be
answered, the request fails with `NoStationsWithElevationError`.

An `elevation-unknown` warning names a parameter
with no value and fewer stations left than it needs (one for a summary, three for an interpolation).

With three or more
left that do not surround the point, the warning is `point-not-surrounded`, or `elevation-unknown` where a station
within 1 km was left out. Before 0.211.0 some of these cases gave an empty or null interpolation without an error or a
warning. For pressure, a height outside -500 to 9000 m is refused.

A station named as the point (`*_by_station_id`) is answered at its own height unless you give another. For readings
as they were taken, pass its coordinates to `interpolate` instead.

<details>
<summary>Why it matters, and special cases</summary>

- Around Garmisch the stations within 40 km span 630 m to 2956 m, which is 15 K of air temperature and some 250 hPa
  of pressure at one time. Blending them uncorrected treats a difference in height as one in place.
- The height is not taken from the stations: one interpolated from them would cancel out of the correction.
- Some providers list no height at all (FMI and IPMA among them), so a corrected quantity with
  an elevation is refused there.
- A `noaa/ghcn` station at 0.0 keeps its height if the list of another resolution of the request gives one. Named as
  the point, a station at 0.0 asks without an elevation. A 0.0 of any other provider is a height.
- A station with a height outside -500 to 9000 m is left out for pressure; named as the point, it gives no elevation.

</details>

### How good the pressure correction is

Hourly pressure of one MeteoSwiss station, brought to the height of another at most 40 km away and compared with what
that one read, in winter 2022/23 and summer 2023. Mean error, and the error 95 % of the hours stay within, in hPa:

| Height difference | Winter | Summer | Not corrected |
| --- | --- | --- | --- |
| below 100 m | 0.6 (2.1) | 0.5 (2.0) | 5 |
| 100 to 300 m | 1.1 (4.8) | 1.3 (5.7) | 21 |
| 300 to 600 m | 1.5 (3.4) | 1.8 (3.7) | 49 |
| 600 to 1000 m | 2.2 (5.3) | 3.2 (6.2) | 84 |
| 1000 to 1500 m | 2.9 (7.0) | 5.1 (9.1) | 129 |
| 1500 to 2000 m | 4.2 (10) | 6.3 (11) | 176 |
| over 2000 m | 5.6 (14) | 8.1 (16) | 235 |

Beyond about 1000 m it is off by several hPa, as much as a change of the weather, so it then tells the level and not
small differences from day to day.

An interpolation from the surrounding stations, as computed before 0.211.0, was off by 1.6 hPa (winter) and
2.4 hPa (summer), and by 1.3 hPa where all stations are within a few hundred metres of one another, as around Berlin.
The height is the ground's: a barometer mounted higher or lower is off by about 1 hPa per 10 m. To compare places,
ask for pressure reduced to sea level.

## What is left out

Neither `interpolate` nor `summarize` covers what says nothing about a point when taken from a station elsewhere:

- quality marks (they are the `quality_flags` column of `values`);
- the error or uncertainty of a station's own reading or forecast (`error_absolute_*`, `*_uncertainty`);
- the temperature of one body of water and the quantities of a road
  (`road_surface_condition*`);
- the layers of a station's own sky or ground (`cloud_*_layer1` to `4`, `frozen_ground_layer_*`,
  `thawing_thickness_*`);
- wind directions: a blend of 350° and 10° gives south, and a calm is null, so a summary would take a bearing from a
  station farther out;
- events and codes a source writes only where they happened (`weather_type_*`, `count_days_multiday_*` of NOAA GHCN,
  the observed `weather`, `weather_past`, `weather_secondary_past`; `weather` also where a source writes a code
  for clear sky, as HungaroMet does, since a code of one station says nothing of a point), and
  `precipitation_form_observer` and `precipitation_form_secondary_observer`, which have no code for a dry day;
- the classes of pollen load, which are given for regions without a position;
- values computed from a station's position or kept for the record (`sun_zenith_angle`, `true_local_time_offset`,
  `count_days_valid_*`, `count_days_in_month`, `count_hours_in_month`, `*_measurement_method`,
  `climate_correction_factor`);
- a running total since a date of the source's own (`precipitation_amount_water_year`);
- soil temperatures of an unrecorded cover (`temperature_soil_*_unknown_*`), leaf wetness and the optical density of
  a cloud.

**Summarized only**, never averaged: `precipitation_form`, `precipitation_index`, `precipitation_type_flags`,
`weather_significant*`, `weather_last_6h`, `visibility_index`, `soil_state_index`, the `count_days_*`,
`count_weather_type_*` and `count_hours_cooling_degree` of a station, `phenology_*` and `uv_index_max`.
