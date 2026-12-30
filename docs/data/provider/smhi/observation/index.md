# Observation

Measurements of the weather stations in Sweden, 1-minute, 15-minute, hourly, daily and monthly.

```{provider-facts} smhi/observation
```

## A first request

The daily mean temperature of the first week of July 2024 in Stockholm (station `98230`):

<!-- tabs -->

**Python**

```python
from wetterdienst.provider.smhi.observation import SmhiObservationRequest

request = SmhiObservationRequest(
    parameters=[
        "daily/data/temperature_air_mean_2m",
    ],
    start="2024-07-01",
    end="2024-07-07",
)
values = request.filter_by_station_id("98230").values().all()
print(values.df)
```

**Command line**

```bash
wetterdienst values \
  --provider=smhi \
  --network=observation \
  --parameters=daily/data/temperature_air_mean_2m \
  --stations=98230 \
  --timestamp=2024-07-01/2024-07-07
```

**REST**

```bash
curl -G "https://wetterdienst.eobs.org/api/v1/values" \
  -d "provider=smhi" \
  -d "network=observation" \
  -d "parameters=daily/data/temperature_air_mean_2m" \
  -d "stations=98230" \
  -d "timestamp=2024-07-01/2024-07-07"
```

**MCP**

The [MCP](../../../../usage/mcp.md) tool `values`:

```json
{
  "provider": "smhi",
  "network": "observation",
  "parameters": "daily/data/temperature_air_mean_2m",
  "stations": "98230",
  "timestamp": "2024-07-01/2024-07-07"
}
```

<!-- /tabs -->

## What to watch for

- **History:** the checked archive and the latest months are merged for you.
- **1-minute** values cover only the latest day.
- **Sunshine and radiation** are the hourly dataset `solar`, measured at the radiation stations.
- **Quality:** `G` is a checked value, `Y` may be unchecked, suspect or aggregated ([more](#quality-flag)).

## Datasets

```{provider-matrix} smhi/observation
```

<details>
<summary>Periods and the quality flag</summary>

#### Overview

SMHI's Open Data platform provides access to 1-minute, 15-minute, hourly, daily and monthly
observation values from SMHI's meteorological station network across Sweden. No API
key or registration is required — the API is fully public.

SMHI splits history into overlapping periods: `corrected-archive` (quality-controlled
data up to roughly 3 months ago) and `latest-months` (the last ~4 months, still under
quality control). Both are fetched and merged automatically, so a request spanning the
boundary between them gets complete coverage without any extra configuration.

The `1_minute` resolution is different: SMHI only exposes a short rolling window for it
(via the `latest-day` period) — no historical backfill at all, similar to a real-time
observation feed.

Not every station measures every parameter — a station/parameter combination that
SMHI doesn't have simply contributes no rows, the same as a station reporting no data
for a requested date range. wetterdienst asks for no file of a parameter at a station that SMHI's
station list of the parameter does not have. A station the list has is asked for both periods,
whatever dates the list states for it, as the list is kept for twelve hours and lags the files; a
station that SMHI adds to a parameter is asked for it once the list is read anew.

Sunshine and radiation are the hourly dataset `solar`, apart from `data`: the radiation stations
mostly measure nothing else.

#### Quality flag

Every value comes with SMHI's `Kvalitet` code in `quality_flags`, as the file writes it. Per SMHI (customer
service, by mail, 2026-11-19): `G` is a verdict on a value after it was checked. `Y` is mostly that too, but it is also
the flag of a value that was not checked and of aggregated values (the 24 h maximum and minimum temperature are `Y`;
the values they are built from tell whether they are good). Leaving aggregates out, `Y` means the value is not checked
or was marked suspect by at least one control: no fault in the value, but a somewhat greater risk than `G`, so use it
with some caution. Not even `G` is a guarantee. Before 2010 only every third hour was checked.

wetterdienst returns the code and does not judge `Y`: it mixes unchecked, suspect and aggregated values, so it is no
verdict that the value failed a check. The reasoning is in
[plausibility](../../../plausibility/judging.md#the-sources-own-verdict-source).

</details>

## License

Data is © SMHI, licensed under
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). See SMHI's
[terms of use](https://www.smhi.se/data/om-smhis-data/villkor-for-anvandning) (in Swedish) for the
conditions.

```{toctree}
:hidden:

1_minute.md
15_minutes.md
hourly.md
daily.md
monthly.md
```
