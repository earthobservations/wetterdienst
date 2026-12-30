# Daily data

```{provider-resolution} hungaromet/observation/daily
```

## Which day a value covers

Automatic stations (`data`):

- Maximum and minimum temperature: 18 UTC of the day before to 18 UTC of the date.
- `precipitation_amount`: HungaroMet states 06 UTC of the date to 06 UTC of the next day. The data show 05:40 to 05:40.
- Other means, sums and gusts: 23 UTC of the day before to 23 UTC of the date. HungaroMet states no hours for them; this
  was found by comparing them with the hourly values.

Rain stations (`rain`), in Hungarian local time:

- `precipitation_amount`: 06:45 of the date to 06:45 of the next day.
- `snow_depth`: one reading, at 06:45 of the date.

More in [Time zones and reference times](../../../time_reference/hungaromet.md).

## Datasets

### data

```{provider-dataset} hungaromet/observation/daily/data
```

### rain

```{provider-dataset} hungaromet/observation/daily/rain
```
