# 1-minute data

```{provider-resolution} dwd/observation/1_minute
```

At the source: [source folder](https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/1_minute/)

## Datasets

### precipitation

```{provider-dataset} dwd/observation/1_minute/precipitation
precipitation_index: A code, see below.
```

At the source: [source folder](https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/1_minute/precipitation/) · [description](https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/1_minute/precipitation/DESCRIPTION_obsgermany-climate-1min-rr_en.pdf)

<details>
<summary>Codes of precipitation</summary>

Codes (precipitation_index):

| code | meaning, if QN = 1                                                 | meaning, if QN > 1 |
|------|--------------------------------------------------------------------|--------------------|
| 0    | no precipitation, permanent sensor installed                       | no precipitation   |
| 1    | precipitation, permanent sensor installed                          | precipitation      |
| 2    | no precipitation, heating in operation, permanent sensor installed | not defined        |
| 3    | precipitation, heating in operation, permanent sensor installed    | not defined        |

</details>
