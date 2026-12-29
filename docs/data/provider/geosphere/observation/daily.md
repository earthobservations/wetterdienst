# Daily data

```{provider-resolution} geosphere/observation/daily
```

At the source: [source folder](https://data.hub.geosphere.at/dataset/klima-v2-1d)

## Which day a value covers

A value is dated with its day. The hours depend on the parameter.

- `precipitation_amount`: 06 UTC of the date to 06 UTC of the next day.
- `temperature_air_max_2m`, `temperature_air_min_2m`: 18 UTC of the day before to 18 UTC of the date.
- `radiation_global`, `sunshine_duration`, `wind_gust_max`: 23 UTC of the day before to 23 UTC of the date.
- `snow_depth`: one reading, at 06 UTC of the date.
- Means of pressure, humidity, cloud cover and wind: from the readings at 06, 13 and 18 UTC.

More in [Time zones and reference times](../../../time_reference/geosphere.md).

## Datasets

### data

```{provider-dataset} geosphere/observation/daily/data
```

At the source: [source folder](https://data.hub.geosphere.at/dataset/klima-v2-1d)
