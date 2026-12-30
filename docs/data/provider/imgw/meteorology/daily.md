# Daily data

```{provider-resolution} imgw/meteorology/daily
```

At the source: [source folder](https://danepubliczne.imgw.pl/data/dane_pomiarowo_obserwacyjne/dane_meteorologiczne/dobowe/)

## Which day a value covers

A value is dated with its day. The hours depend on the dataset and the parameter.

`synop`:

- Means: 00 to 24 UTC.
- `precipitation_amount`: 06 UTC of the date to 06 UTC of the next day.
- Maximum and minimum temperature: 18 UTC of the day before to 18 UTC of the date.
- `snow_depth`: one reading, at 06 UTC of the date.

`climate` and `precipitation`:

- `precipitation_amount`: 06 UTC of the date to 06 UTC of the next day.
- IMGW does not state the hours of the maximum and minimum temperature, nor the hour of the snow depth of `precipitation`.

More in [Time zones and reference times](../../../time_reference/imgw.md).

## Datasets

### climate

```{provider-dataset} imgw/meteorology/daily/climate
cloud_cover_total_mean: From 0 to 100.
```

At the source: [source folder](https://danepubliczne.imgw.pl/data/dane_pomiarowo_obserwacyjne/dane_meteorologiczne/dobowe/klimat/)

### precipitation

```{provider-dataset} imgw/meteorology/daily/precipitation
```

At the source: [source folder](https://danepubliczne.imgw.pl/data/dane_pomiarowo_obserwacyjne/dane_meteorologiczne/dobowe/opad/)

### synop

```{provider-dataset} imgw/meteorology/daily/synop
cloud_cover_total_mean: From 0 to 100.
```

At the source: [source folder](https://danepubliczne.imgw.pl/data/dane_pomiarowo_obserwacyjne/dane_meteorologiczne/dobowe/synop/)
