# Observation

Measurements of the weather stations in Czechia, from 10-minute to annual values.

```{provider-facts} chmi/observation
```

## A first request

The daily mean temperature of the first week of July 2024 at Praha-Karlov:

<!-- tabs -->

**Python**

```python
from wetterdienst.provider.chmi.observation import ChmiObservationRequest

request = ChmiObservationRequest(
    parameters=[
        "daily/data/temperature_air_mean_2m",
    ],
    start="2024-07-01",
    end="2024-07-07",
)
values = request.filter_by_station_id("0-20000-0-11519").values().all()
print(values.df)
```

**Command line**

```bash
wetterdienst values \
  --provider=chmi \
  --network=observation \
  --parameters=daily/data/temperature_air_mean_2m \
  --stations=0-20000-0-11519 \
  --timestamp=2024-07-01/2024-07-07
```

**REST**

```bash
curl -G "https://wetterdienst.eobs.org/api/v1/values" \
  -d "provider=chmi" \
  -d "network=observation" \
  -d "parameters=daily/data/temperature_air_mean_2m" \
  -d "stations=0-20000-0-11519" \
  -d "timestamp=2024-07-01/2024-07-07"
```

**MCP**

The [MCP](../../../../usage/mcp.md) tool `values`:

```json
{
  "provider": "chmi",
  "network": "observation",
  "parameters": "daily/data/temperature_air_mean_2m",
  "stations": "0-20000-0-11519",
  "timestamp": "2024-07-01/2024-07-07"
}
```

<!-- /tabs -->

## What to watch for

- **Station ids** are WIGOS ids, such as `0-20000-0-11519`.
- **10-minute and hourly** need a date range and begin with 2018.
- **Daily values** are one per day and element: a mean where CHMI gives one, otherwise the reading of a fixed hour.
- **Daily files** are not limited to 2018 on.

## Datasets

```{provider-matrix} chmi/observation
```

<details>
<summary>Stations, files, codes and quality verdict</summary>

#### Overview

CHMI's open-data portal provides access to historical climate observations from the
Czech Hydrometeorological Institute's station network across Czechia at 10-minute, hourly,
daily, monthly and annual resolution. No API key or registration is required — the portal is
fully public.

Station metadata comes from `metadata/meta1.csv`. A station whose sensor was relocated appears
under several operational periods; these are collapsed to a single station using the most recent
position for the coordinates and the full extent for the operational dates. The catalogue does
not expose a region, so `region` is always null, and a station's `end_timestamp` is null while it
is still active. The catalogue is one list for every resolution and element, so for the `daily`,
`monthly` and `annual` resolutions a stations request lists only the stations that have a file of
one of the requested parameters (each parameter is one element, such as `T` or `SRA`; a whole
dataset requests them all), read from the directories of the portal, one per category of the
requested elements. The `10_minutes` and `hourly` resolutions list the stations that can have files
there. Their files are one per month under a directory per year (up to about 2.4 MB each, eight
years), which every request would have to read, so the list is cut by what is known without them:
the files begin with 2018, so a station whose period ended before it is left out, and so is one with
no daily file of an element that is read (the daily directories are cached, as a daily request reads
them). A live test holds that no year directory is before 2018 and that the stations with a file of
an element read in the first and the latest year of each category (252 of the 257 with a 10 minute
file, all 435 with an hourly one, in 2018-2025) have a daily file and are listed; the other five
have files in the years between only, and pass as well. Of the 1,603 stations of `meta1.csv`, 767
are listed (read 2026-10-30). Every file of the `daily`, `monthly` and `annual` directories has a
station in `meta1.csv` (read 2026-10-30; before CHMI updated it, the files of 29 monthly and 22
annual stations had none).

Observations are addressed per station and element. The `daily`, `monthly` and `annual`
resolutions store one flat CSV per station/element (e.g. `dly-<WSI>-T.csv`); the `10_minutes`
and `hourly` resolutions store one CSV per station/element/month under a year sub-directory, so
they require a date range. The 10-minute and hourly files only reach back to 2018.

The hourly files are the SYNOP reports. CHMI publishes the station-level pressure `P` there for 2018
to 2024 only; the files of 2025 hold the pressure reduced to sea level (`P_hm`, the
parameter `pressure_air_sea_level`, which the older years hold too) and the three-hour pressure
tendency `ppp` (not read). `P_hm` is another quantity than `P`, not its successor. A window that
reaches past 2024 warns (`parameter-ended`) that the hourly `pressure_air_site` has no values from
2025 on; the `10_minutes` resolution still publishes it.

The `daily` files may hold several time functions — the daily mean (`AVG`) alongside fixed-term
readings — so the appropriate one is selected per parameter and timestamps are normalised to the
calendar day. The `monthly`/`annual` files additionally carry an aggregation function, so the
climatological mean of daily means/maxima/minima is used for temperature and the total for
precipitation.

Not every station measures every parameter — a station/parameter combination that CHMI doesn't
have simply contributes no rows.

CHMI's station catalogue (`meta1.csv`) also lists two stations abroad, Reykjavik
(`0-20000-0-04030`) and Marambio Base in Antarctica (`0-20000-0-89055`). The portal has no file
for them in any resolution (checked 2026-10-29), so they are left out of the station lists.

#### Wind

CHMI documents none of this. Its files give an element a short name and a unit and no more, so what follows about the
meaning of the elements was read from the data (Praha-Ruzyně, Brno-Tuřany and Cheb, August 2025):

- A 10-minute value is of the ten minutes that end at its timestamp. The gust's time, `Casmax`, fits the daily one only
  that way.
- `F` and `Fprum` are two series of the wind speed, close to each other and not equal. CHMI states a statistic for
  `Fprum` ("prům", mean) and none for `F`, and does not say how either is averaged, nor over how many seconds a gust is.
  Cheb writes `Fprum` in whole m/s (August 2025, and January and November 2025).
- A wind direction of 360 is north. `Dprum` writes north as 0 too.
- A day whose gust is 0 is written with the gust direction 0, a calm: the direction is null, with `raw:0.0`.
- At 10 minutes `F` and `Fmax` are never 0 in the files read, and CHMI does not say how it writes a calm. `Fprum` is 0
  where a light mean is rounded to whole m/s (368 of 4,464 readings at Cheb in August 2025), beside a gust above 0, so it
  is no sign of a calm and nothing is mapped. A `Dprum` of 0 beside such an `Fprum` of 0 is therefore kept, as north.
- CHMI's `meta3.csv` names a flag `V` ("Variable") of `D` and `Dmax`. It is handed on as `element:V` in
  `quality_flags`; no file read holds one, so what value stands beside it is not known.
- `Casmax`, the time of the gust (10 minutes: seconds after the start of the ten minutes; daily: the clock time in
  UTC+1, written `hhmm`), is not read: it is a time and no measurement.

#### The source's own verdict (`source`)

The daily, hourly and 10 minute files give every value a `QUALITY`, the plain flag of `quality_flags`, which CHMI explains in
[`meta4.csv`](https://opendata.chmi.cz/meteorology/climate/historical_csv/metadata/meta4.csv) (read 2026-11-02). The check
`source` reads the two codes it words as a verdict: `1` "Suspect/Podezřelá hodnota", the milder level, and `2`
"Poor/Hodnota s nízkou kvalitou, podezřelá, zatím nepoužívat" ("value of low quality, suspect, do not use yet"), the
worse one. `hard` nulls `2` and only flags `1` as `1,suspect:source`. Not read: `0` "Good/Kvalitní hodnota", `3`
"Estimated/Odhadnutá hodnota", `4` "Missing/Chybějící hodnota" and `5` "Unknown/Kvalita neznámá". The monthly and annual
files have no `QUALITY`, so the check judges nothing there. A `QUALITY` of 1 or 2 is rare: none of the files of a sample
of the three resolutions (the first three files of three directories each, 2026-11-02) holds one, they carry 0, 3 and 4, so
the test of the mapping is a row written as `meta4.csv` words it.

With `plausibility={"source": "hard"}` the value is null and the token is `rejected:source,raw:<text>`, except
for the milder level `Suspect`, which stays `suspect:source`; the default is `soft`, which keeps the value and writes
`suspect:source` for both, so interpolation, summaries and `min_coverage` leave it out. See [the check `source`](../../../plausibility/judging.md#the-sources-own-verdict-source).

</details>

## License

Data is © Czech Hydrometeorological Institute (CHMI), licensed under
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). See
[CHMI open data](https://opendata.chmi.cz/) and the [provider page](../index.md) for the sources of the licence.

```{toctree}
:hidden:

10_minutes.md
hourly.md
daily.md
monthly.md
annual.md
```
