# Daily data

```{provider-resolution} meteofrance/observation/daily
```

## Which day a value covers

A value is dated with its day. In mainland France:

- `precipitation_amount`, `snow_depth_new`: 06 UTC of the date to 06 UTC of the next day.
- `snow_depth`: one reading, at 06 UTC.

Météo-France states no hours for these. They were found by comparing values:

- `temperature_air_max_2m`: 06 UTC of the date to 06 UTC of the next day.
- `temperature_air_min_2m`: 18 UTC of the day before to 18 UTC of the date.
- `temperature_air_mean_2m`: 00 to 24 UTC.

Each overseas department has its own fixed offset from UTC, without daylight saving time. The hours of the other values are not verified.

More in [Time zones and reference times](../../../time_reference/meteofrance.md).

## Datasets

### core

```{provider-dataset} meteofrance/observation/daily/core
```

### others

```{provider-dataset} meteofrance/observation/daily/others
```
