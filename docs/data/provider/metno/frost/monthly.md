# Monthly data

```{provider-resolution} metno/frost/monthly
```

## Datasets

### data

```{provider-dataset} metno/frost/monthly/data
```

## Notes

The monthly precipitation sum is the series of `timeOffset` `PT6H`: the month `M`, stamped on its first day, is the sum
from 06 UTC on the last day of the previous month to 06 UTC on the last day of `M` (Frost: "the value of February 2018
has referenceTime = 2018-02-01T00:00 and is based on the period from 2018-01-31T06:00 to 2018-02-28T06:00"). Frost keeps
an 18-18 UTC series of it too at 964 of the 2,388 stations of its time-series listing (612 of them in the station list), which the reader used to return where there is one. See the
section [The two series of the daily and monthly precipitation sum](index.md#the-two-series-of-the-daily-and-monthly-precipitation-sum)
of the Frost page, which also says what the monthly mean temperature returns
([the two series of the mean](index.md#the-two-series-of-the-daily-and-monthly-mean-temperature)).

At a station with several heights the monthly mean temperature and humidity are of 2 m and the mean and the maximum of the
wind of 10 m, each where that height has a value, and otherwise of the nearest other height
([Sensors at several heights](index.md#sensors-at-several-heights)). The mean and the maximum of a month are chosen apart.
