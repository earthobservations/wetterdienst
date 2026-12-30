# 1-minute data

Live/rolling data with no fixed historical window — SMHI only exposes a short rolling
window for 1-minute data (via the `latest-day` period), similar to a real-time
observation feed.

```{provider-resolution} smhi/observation/1_minute
```

SMHI's listing says every minute. That holds for automatic stations; others report every 5 minutes or once an hour
(seen on 2026-12-18).

## Datasets

### data

```{provider-dataset} smhi/observation/1_minute/data
```
