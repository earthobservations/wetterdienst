# Hourly data

```{provider-resolution} smhi/observation/hourly
```

## Which hour a value covers

The sunshine, the global irradiance and the 12 hour extremes are stamped at the end of their period (UTC);
SMHI does not state it for any of them, and for the long-wave irradiance the position is not known.

More in [Time zones and reference times](../../../time_reference/smhi.md).

## Datasets

### data

```{provider-dataset} smhi/observation/hourly/data
```

### solar

Measured at SMHI's radiation stations (names ending in `Sol`), about twenty, long-wave radiation at seven of
them. Most of them measure nothing of `data`.

```{provider-dataset} smhi/observation/hourly/solar
```

### cloudiness

The cloud layers, up to four.

```{provider-dataset} smhi/observation/hourly/cloudiness
```

### temperature_extreme

Read at 06 and 18 UTC, over the 12 hours before.

```{provider-dataset} smhi/observation/hourly/temperature_extreme
```
