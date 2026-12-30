# Observation

10-minute, hourly and daily measurements of the automatic weather stations in Belgium.

```{provider-facts} rmi/observation
```

## A first request

The daily mean temperature of the first week of July 2024 at Uccle (station `6447`):

<!-- tabs -->

**Python**

```python
from wetterdienst.provider.rmi.observation import RmiObservationRequest

request = RmiObservationRequest(
    parameters=[
        "daily/data/temperature_air_mean_2m",
    ],
    start="2024-07-01",
    end="2024-07-07",
)
values = request.filter_by_station_id("6447").values().all()
print(values.df)
```

**Command line**

```bash
wetterdienst values \
  --provider=rmi \
  --network=observation \
  --parameters=daily/data/temperature_air_mean_2m \
  --stations=6447 \
  --timestamp=2024-07-01/2024-07-07
```

**REST**

```bash
curl -G "https://wetterdienst.eobs.org/api/v1/values" \
  -d "provider=rmi" \
  -d "network=observation" \
  -d "parameters=daily/data/temperature_air_mean_2m" \
  -d "stations=6447" \
  -d "timestamp=2024-07-01/2024-07-07"
```

**MCP**

The [MCP](../../../../usage/mcp.md) tool `values`:

```json
{
  "provider": "rmi",
  "network": "observation",
  "parameters": "daily/data/temperature_air_mean_2m",
  "stations": "6447",
  "timestamp": "2024-07-01/2024-07-07"
}
```

<!-- /tabs -->

## What to watch for

- **Quality:** `quality_flags` is `1` for a validated value and `0` otherwise.
- **Rejected values:** readings no sensor can have produced are null.
- **The 10-minute stamp** is read as the end of its interval ([more](#the-stamp-of-the-10-minute-record)).

## Datasets

```{provider-matrix} rmi/observation
```

<details>
<summary>The service, quality, one station's sunshine and the time stamps</summary>

#### Overview

RMI's open data service provides observations from its network of automatic weather stations
(AWS) in Belgium, at 10-minute, hourly and daily resolution. Data is served through RMI's
key-less GeoServer WFS endpoint (GeoJSON); no authentication is required.

Each resolution is exposed as its own feature type (`aws_10min`, `aws_1hour`, `aws_1day`). The
provider queries one feature type with a CQL filter (`code = <station> AND timestamp >= <start>
AND timestamp <= <end>`), which returns every parameter for that station in the requested window as one
wide feature per timestamp. A long window is read in several such queries, one after the other: by three months for
10-minute data and by twelve for hourly. Station metadata comes from the `aws_station` feature type.

All timestamps are true UTC instants; daily aggregates are labelled at UTC midnight. The values
therefore need no timezone adjustment.

Each value carries a code in `quality_flags` derived from the source `qc_flags` validation map: `1`
when the parameter is validated, `0` when it is not.

A value outside the physical range of its parameter, which no sensor can have produced (the check `range`, hard by
default), is null and keeps what the source wrote as the last token of `quality_flags`, `rejected:range,raw:4021`
(`0,rejected:range,raw:4021`); with `plausibility={"range": "soft"}` it is kept and flagged `suspect:range`
([plausibility checks](../../../plausibility.md)). The
bounds are those of the one table every provider is held to: generous, so a record is never outside them, and dependent
on the resolution where the amount grows with the span. Rain is held to 350 mm in 10 minutes and an hour and 1,850 mm in a
day, sunshine to the span and 5 % (10.5, 63 and 1,512 minutes), and a gust to 115 m/s. The daily layer has a `temp_max` of
1003 to 6013 degrees on 48 days (station 6414 on 2003-08-06: 4021), a `temp_avg` of 72 to 342 degrees
on 21, a relative humidity of -6999 % (6494), a radiation of -99999 W/m2 (6484), a sunshine of
3,808 to 13,851 minutes in a day (6459, 6477) and a gust of 81.5 m/s (station 6414 on 2003-10-09);
the hourly layer has gusts of 569.7 and 445.3 m/s, the 81.5 m/s again, and 29 hours of more than 60
minutes of sunshine (63.86, 373 and 1,282 minutes among them; those above 63 minutes are null, the others stay). The 81.5 m/s lie inside the 115 m/s of the table, which
no world bound can tell from the 113.2 m/s on record, so the gust stays (it is `validated: false`; no check finds it, since `step` does not judge gusts), as does the next highest gust of the daily layer, 51.05 m/s (6434,
2002-12-30). The long shape drops the rows without a value by default, so the token shows with
`drop_nulls=False`.

#### Sunshine of station 6477 (GH-3031)

The `sun_duration` of station 6477 is flagged `suspect:stuck` in `quality_flags` and kept (`0,suspect:stuck`: the check
`stuck`, soft by default), in three periods of every resolution (10-minute, hourly, daily), because the sensor
was stuck or dead and the values lie inside every range. With `plausibility={"stuck": "hard"}` it is null, with the
source's value as `0,rejected:stuck,raw:980`. The source does not say so: its `validated`
flag for sunshine is false on 7,720 of the 8,134 days of the daily layer (2004-06-30 to 2026-10-16,
read 2026-10-17), so `quality_flags` `0` tells nothing here.

- From 2016-04-30 to 2017-05-31 (397 days, 470 to 1,440 minutes) the daily sunshine follows the length
  of the day in steps of ten minutes, whatever the weather: 980 minutes on each day from 2016-06-06 to
  2016-07-05 and again on 2016-12-22, 910 minutes on 2016-05-10 with a mean radiation of 93.6 W/m2.
  Thirteen of these days read exactly 1,440 minutes, a full day of sunshine in December (2016-12-23
  to 2017-01-01, 2017-01-06, 2017-02-18 and 2017-02-19). The 10-minute values of 2016-12-24 are all
  10 (144 of 144) and the hourly ones all 60. The longest day of Belgium is 998 minutes at 51.5 degrees
  north (with refraction), so a range alone would reach the 1,440 minutes and not the 980.
- From 2015-04-25 to 2015-08-19 (117 days) and from 2017-06-02 to 2017-09-19 (110 days) every day
  reads 0 minutes, in summer: the sensor did not measure (all 24 hours of 2015-06-15 and 2017-07-15
  read 0, and so do the 10-minute values of 2017-07-15 from 10:00 to 14:00).

The periods are a list in the reader (`_NO_SUNSHINE`), read off the layers on 2026-10-17; the rest of
the station's series, and the other stations, are not touched. Other sensors of 6477 were not checked.

#### The stamp of the 10-minute record

The 10-minute stamp is read as the end of its interval, as RMI's documentation words it ("over the last 10 min"), and
that fits the daily sum, the hourly mean and the global radiation. One observation goes against it for the other
parameters: at Uccle (6447) RMI's SYNOP layer at hour H equals the 10-minute record stamped H-10 (wind speed and
direction to the digit, station pressure within 0.03 hPa, precipitation within 0.15 mm in 91 of 91 reports). Either
the SYNOP layer is built from the record one step before the hour, or these stamps are interval starts. The data
cannot settle it; RMI has not answered (2026-11-22). The library keeps the end reading, and the row of the
[time reference](../../../time_reference/rmi.md) stays unverified ([GH-3137](https://github.com/earthobservations/wetterdienst/issues/3137)).

</details>

## License

Data is © RMI (Royal Meteorological Institute of Belgium) and licensed under
[Creative Commons Attribution 4.0 International (CC BY 4.0)](https://creativecommons.org/licenses/by/4.0/).
RMI's catalogue records of the 10-minute, hourly and daily data
([`RMI_DATASET_AWS_10MIN`](https://opendata.meteo.be/geonetwork/srv/api/records/RMI_DATASET_AWS_10MIN/formatters/xml),
[`_1HOUR`](https://opendata.meteo.be/geonetwork/srv/api/records/RMI_DATASET_AWS_1HOUR/formatters/xml),
[`_1DAY`](https://opendata.meteo.be/geonetwork/srv/api/records/RMI_DATASET_AWS_1DAY/formatters/xml))
all state the licence (CC BY 4.0); the [opendata.meteo.be](https://opendata.meteo.be/) platform has the
terms of use.

```{toctree}
:hidden:

10_minutes.md
hourly.md
daily.md
```
