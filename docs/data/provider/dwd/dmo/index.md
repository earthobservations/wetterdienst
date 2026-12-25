# DMO

## Overview

[DMO](https://www.dwd.de/DE/leistungen/met_verfahren_ptp_dmo/met_verfahren_ptp_dmo.html) is a new forecast product of 
the DWD that takes model output and extracts it at known meteorological stations to produce consumable timeseries. In 
opposition to the Mosmix product, DMO is not a statistical postprocessing but a pure extraction of model output. The DMO 
product is available for the ICON model in its global (ICON) and regional (ICON-EU) configuration. For ICON-EU, the DMO 
product is available in hourly resolution with a lead time of 78 hours. For ICON, the DMO product is published as two 
files: hourly out to a lead time of 78 hours, and 3-hourly from 78 out to 168 hours. The long file starts where the 
short one ends -- it is not a 3-hourly grid over the whole 168 hours.

Which parameters a run carries depends on that lead time. Each run carries the same 21 elements, except that the
3-hourly run substitutes the 3-hourly radiation and precipitation fields for their 1-hourly counterparts. `icon`
declares both families, so with the default `lead_time="short"` the four 3-hourly parameters
(`precipitation_amount_last_3h`, `radiation_short_wave_net_last_3h`, `radiation_long_wave_net_last_3h` and
`water_equivalent_snow_depth_new_last_3h`) are not carried, and with `lead_time="long"` the three 1-hourly ones
(`precipitation_amount_last_1h`, `radiation_global` and `water_equivalent_snow_depth_new_last_1h`) are not
either. Asking for the values of one of those by name raises a `ParameterNotCarriedError` naming the lead time
that carries it; asking for the whole dataset, or for every parameter in it by name, is not refused, and returns
data only for the parameters the requested run carries. `icon_eu` publishes only the 78-hour run, so its
parameters are all carried by the default `lead_time="short"`, and `lead_time="long"` is refused for it with a
`ParameterNotCarriedError` (HTTP 400) that names what the product publishes.

## Update date

A forecast is dated by its model run: the `data_updated_at` of the
[`metadata`](../../../../usage/restapi/answers.md#when-the-data-was-updated) of an answer is the run the forecast is of (the `IssueTime` that the file states), not the time DWD published the file, so it
is the same however often the run is read, and `retrieved_at` less `data_updated_at` is how old the forecast is.

The `rr1`, `rr3`, `rad1h` and `rads3` of ICON, which the model writes a little below 0 now and then, are held to the
[plausibility](../../../plausibility.md) check `floor`: by default (hard) the value is set to 0.0 and the number stays as
`rejected:floor,raw:-0.1`; with `plausibility={"floor": "soft"}` the value is kept as ICON wrote it and flagged
`suspect:floor`. Only round-off is clipped (down to -0.2 mm of precipitation, -0.01 MJ/m2, that is -1 J/cm2, of radiation):
a value further below is no round-off, is not set to 0 and is flagged `suspect:range`.

The [station names](../mosmix/index.md#station-names) are written as for MOSMIX.

```{toctree}
:hidden:

hourly.md
```
