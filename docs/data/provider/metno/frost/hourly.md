# Hourly data

```{provider-resolution} metno/frost/hourly
```

## Datasets

### data

```{provider-dataset} metno/frost/hourly/data
```

## Notes

`-1` of the precipitation sum is read as no precipitation, `0.0`, from 1982 on and is `null` before. That is our reading:
Frost's table lists the code for `sum_over_undefined_period(precipitation_amount PT1H)` and not for this element. See the
section [The code -1 of the precipitation sums](index.md) of the Frost page for the evidence.

The `-3` of `wind_direction_mean_last_10min` ("No unique wind direction is given when winds are weak") and of `snow_depth`
("Not possible to measure snowdepth") is `null` with `raw:-3`; the `-1` of `snow_depth` ("Zero snowdepth or partial snow
cover") is `0.0` with `raw:-1`, and a `0` ("Snowdepth less than 0.5 cm") stays `0.0`. See the section
[The other coded values](index.md) of the Frost page for the evidence.

A `0` of `wind_direction_mean_last_10min` is a calm where the wind speed of the same time and height is 0: it is `null`
with `raw:0`, as for every provider that writes a calm ([Special values](../../../special_values.md#wind)). Frost writes
north as 360. A `0` beside a speed above 0 stays `0.0`. The speed is read from the answer, which holds the whole dataset
whatever parameters were asked for, so it is there for a request of the direction alone.

**At a station with several heights** (71 stations have had a wind speed at more than one, 10 m and 2 m among them; the
temperature and the humidity have 2 m and another) a time is served from one height
([#3844](https://github.com/earthobservations/wetterdienst/issues/3844)): `temperature_air_2m` and `humidity_relative`
from 2 m, where that height has a value, and otherwise from the other height that has one (the nearest to the standard).
The height does not depend on the order of Frost's answer, which lists the highest first. The wind speed and the bearing
(`wind_speed_mean_last_10min`, `wind_direction_mean_last_10min`) are a pair of one height: the 10 m one if it has both a
speed and a bearing, else the nearest height that has both, speed and bearing of it (SN44300 since June 2026 has a 10 m speed
with no 10 m bearing, so its hours are the 2 m pair), else, where no height has both, each of them the 10 m one first. That
last case is the only one in which a bearing stands beside a speed of another height (SN92120 and SN92130 in 1992-02 to
1993-12, speed at 2 m and bearing at 10 m; SN49490 for 4 days in 2013), and no bearing is lost. The speed of a request for
the speed alone is the speed of the pair. A calm or a `-3` at the pair's height is the hour (the `calm-wind-direction` warning counts the calms), and no other
height fills it. The
Frost page ([Sensors at several heights](index.md#sensors-at-several-heights)) has the counts and the standard heights of the
other resolutions. Before, the core kept the first row of Frost's answer that had a value: the 10 m reading of the
wind, but the 10 m reading of the temperature too, though 2 m had one, and a gap at 10 m was filled from 2 m.
