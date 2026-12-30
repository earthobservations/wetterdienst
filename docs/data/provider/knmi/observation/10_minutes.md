# 10-minute data

10-minute in-situ observations. Each value is dated to the end of its 10-minute interval.
A `start` off a 10-minute boundary is floored to one for the request; values outside the requested
`[start, end]` range are then trimmed as usual.

```{provider-resolution} knmi/observation/10_minutes
```

## Datasets

### data

```{provider-dataset} knmi/observation/10_minutes/data
```
