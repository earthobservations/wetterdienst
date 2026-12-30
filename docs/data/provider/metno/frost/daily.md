# Daily data

```{provider-resolution} metno/frost/daily
```

## Which day a value covers

- `precipitation_amount`: 06 UTC of the day before to 06 UTC of the date.
- Maximum and minimum temperature: 18 UTC of the day before to 18 UTC of the date.
- `temperature_air_mean_2m`: the UTC calendar day.
- `snow_depth`: one reading for the date.

More in [Time zones and reference times](../../../time_reference/metno.md).

## Datasets

### data

```{provider-dataset} metno/frost/daily/data
```

## Notes

The daily precipitation sum is the 06-06 UTC series: the date `D` is the sum from `D-1` 06 UTC to `D` 06 UTC. Frost keeps
a second series of it, 18-18 UTC, at 987 of the 2,334 stations of its time-series listing (618 of them in the station list), and the reader used to return that one where there is
one. See the section [The two series of the daily and monthly precipitation sum](index.md#the-two-series-of-the-daily-and-monthly-precipitation-sum)
of the Frost page, which also says what the temperature extremes return.

Frost states that `-1` of the daily precipitation sum is 0.0 mm. It is returned as `0.0` with `raw:-1` as the last token of
`quality_flags`, at every station and in every year, with one exception: SN81930 (Storstilla) up to and including 1993 is a
weekly reader, and its `-1` marks a day nobody read the gauge on (the week's rain is in the next reading), so it is `null` with
`raw:-1` (no row at the default `drop_nulls`). Filter on `raw:-1` to find both
([#3820](https://github.com/earthobservations/wetterdienst/issues/3820)). The monthly sum and the other elements keep their
`-1` as they were. See the section [The daily minus one and the weekly reader](index.md#the-daily-minus-one-and-the-weekly-reader) of the
Frost page.

The `-1` of `snow_depth` ("Zero snowdepth or partial snow cover") is `0.0` with `raw:-1`, a `0` ("Snowdepth less than 0.5
cm") stays `0.0`, and a `-3` ("Not possible to measure snowdepth") is `null` with `raw:-3`. See the section
[The other coded values](index.md) of the Frost page.

At a station with several heights the daily mean temperature and humidity are of 2 m and the mean and the maximum of the wind
of 10 m, each where that height has a value, and otherwise of the nearest other height
([Sensors at several heights](index.md#sensors-at-several-heights)). The mean and the maximum of a date are chosen apart.
