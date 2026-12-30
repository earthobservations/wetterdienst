# 10-minute data

```{provider-resolution} metno/frost/10_minutes
```

## Datasets

### data

```{provider-dataset} metno/frost/10_minutes/data
```

## Notes

There is no `wind_direction_gust_max`. It read `max(wind_from_direction_of_gust PT10M)`, which Frost describes as "Varying
wind direction last 10 minutes. Upper limit": the upper limit of a wind direction that varies, not the direction of the
gust, as the glossary entry says. Frost lists that element only at `PT30M` (119 time series) and `PT1M` (5) and none at
`PT10M`: the listing for `PT10M` answers 404 "No data found", and a request for it 412 at 12 of the 12 stations tried,
four of which return the 10-minute `wind_gust_max` (read 2026-11-07). A request for the name is refused, as for any
parameter that was removed ([the full migration guide](https://github.com/earthobservations/wetterdienst/blob/v0.211.0/docs/usage/migrating.md#windows-gusts-and-other-quantities)).

The gust of a platform is the 10 m sensor's, where it has a value, and otherwise the nearest other height (the platforms have one or two
more at 44 to 142 m, two stations on land one at 2 m): the core used to serve the highest one in 96 % of the intervals
([Sensors at several heights](index.md#sensors-at-several-heights)).
