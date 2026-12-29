# Daily data

```{provider-resolution} nrcs/snotel/daily
```

At the source: [source folder](https://wcc.sc.egov.usda.gov/awdbRestApi/swagger-ui/index.html)

## Which day a value covers

A day is that of the station's standard time, without daylight saving time.

- `precipitation_amount`, and the maximum, minimum and mean temperature: 00 to 24 of the date.
- Snow, `precipitation_amount_water_year` and the observed temperatures: one reading, at 00:00 of the date.

More in [Time zones and reference times](../../../time_reference/nrcs.md).

## Datasets

### snowpack

```{provider-dataset} nrcs/snotel/daily/snowpack
```

At the source: [source folder](https://wcc.sc.egov.usda.gov/awdbRestApi/services/v1/data)

### precipitation

```{provider-dataset} nrcs/snotel/daily/precipitation
```

At the source: [source folder](https://wcc.sc.egov.usda.gov/awdbRestApi/services/v1/data)

### temperature_air

```{provider-dataset} nrcs/snotel/daily/temperature_air
```

At the source: [source folder](https://wcc.sc.egov.usda.gov/awdbRestApi/services/v1/data)

### temperature_soil

```{provider-dataset} nrcs/snotel/daily/temperature_soil
```

At the source: [source folder](https://wcc.sc.egov.usda.gov/awdbRestApi/services/v1/data)
