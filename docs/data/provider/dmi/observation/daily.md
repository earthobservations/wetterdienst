# Daily data

```{provider-resolution} dmi/observation/daily
```

## Which day a value covers

- Danish stations: the local day of the date, midnight to midnight.
- Greenland and Faroe Islands stations: 06 UTC of the date to 06 UTC of the next day.
- `precipitation_amount` measured by hand, at a few Greenland stations: 12 UTC of the date to 12 UTC of the next day.
- `precipitation_amount_max_30min`: from 23:31 of the day before to 24:00 of the date, local time.
- `snow_depth_manual`, `snow_cover`: read by hand once a day, and dated to a day from 06 to 06 UTC.

More in [Time zones and reference times](../../../time_reference/dmi.md).

## Datasets

### data

```{provider-dataset} dmi/observation/daily/data
```
