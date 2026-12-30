# Daily data

```{provider-resolution} fmi/observation/daily
```

## Which day a value covers

FMI does not state the hours of a day. These were found by comparing the daily values with shorter ones:

- `precipitation_amount`: 06 UTC of the date to 06 UTC of the next day.
- Maximum and minimum temperature: 18 UTC of the day before to 18 UTC of the date.

`snow_depth` is one reading for the date, not a value over the day. FMI does not state its hour.

More in [Time zones and reference times](../../../time_reference/fmi.md).

## Datasets

### data

```{provider-dataset} fmi/observation/daily/data
```
