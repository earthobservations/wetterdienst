# Daily data

```{provider-resolution} chmi/observation/daily
```

## Which day a value covers

CHMI does not state the hours of a day. These were found by comparing the daily values with the 10-minute values:

- `precipitation_amount`: 06 UTC of the date to 06 UTC of the next day.
- Maximum and minimum temperature: 20 UTC of the day before to 20 UTC of the date.
- Gust and its direction: 23 UTC of the day before to 23 UTC of the date (the day in UTC+1).

More in [Time zones and reference times](../../../time_reference/chmi.md).

## Datasets

### data

```{provider-dataset} chmi/observation/daily/data
```
