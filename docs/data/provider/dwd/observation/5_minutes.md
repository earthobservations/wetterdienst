# 5-minute data

```{provider-resolution} dwd/observation/5_minutes
```

At the source: [source folder](https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/5_minutes/)

## Datasets

### precipitation

```{provider-dataset} dwd/observation/5_minutes/precipitation
precipitation_index: A code, see below.
```

At the source: [source folder](https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/5_minutes/precipitation/) · [description](https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/5_minutes/precipitation/DESCRIPTION_obsgermany-climate-5min-rr_en.pdf)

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
