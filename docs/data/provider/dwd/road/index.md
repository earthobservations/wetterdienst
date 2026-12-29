# Road

Reports of the road weather stations along German motorways and other roads, every 15 minutes: the road surface, the air, wind and precipitation.

```{provider-facts} dwd/road
```

## A first request

The three road weather stations nearest to Dresden:

<!-- tabs -->

**Python**

```python
from wetterdienst.provider.dwd.road import DwdRoadRequest

request = DwdRoadRequest(
    parameters=[
        "15_minutes/data",
    ],
)
stations = request.filter_by_rank(latlon=(51.05, 13.74), rank=3)
print(stations.df.head(3))
```

**Command line**

```bash
wetterdienst stations \
  --provider=dwd \
  --network=road \
  --parameters=15_minutes/data \
  --latitude=51.05 \
  --longitude=13.74 \
  --rank=3
```

**REST**

```bash
curl -G "https://wetterdienst.eobs.org/api/v1/stations" \
  -d "provider=dwd" \
  -d "network=road" \
  -d "parameters=15_minutes/data" \
  -d "latitude=51.05" \
  -d "longitude=13.74" \
  -d "rank=3"
```

**MCP**

The [MCP](../../../../usage/mcp.md) tool `stations`:

```json
{
  "provider": "dwd",
  "network": "road",
  "parameters": "15_minutes/data",
  "latitude": 51.05,
  "longitude": 13.74,
  "rank": 3
}
```

<!-- /tabs -->

## What to watch for

- **Extra:** reading the reports needs the `bufr` extra.
- **Time window:** values need a `timestamp`, or `start` and `end`.
- **Station list:** it can hold only the stations that reported in the last 3 hours ([why](#overview)).
- **Quality:** the first token of `quality_flags` is the station's own verdict ([more](#the-sources-own-verdict-source)).

## Datasets

```{provider-matrix} dwd/road
```

<details>
<summary>The reports, the station list and the station's own quality verdict</summary>

#### Overview

Road weather stations ("Straßenwetter") report conditions relevant to traffic and road safety. Most stand along
German motorways and other roads, and are run by road operators, not by the DWD. The DWD publishes their reports,
and Wetterdienst exposes them at 15-minute resolution.

The data is published as
[weather reports](https://opendata.dwd.de/weather/weather_reports/road_weather_stations/) in
BUFR format, so parsing requires the optional `bufr` dependency extra. Station
metadata is resolved from the DWD
[station list](https://www.dwd.de/DE/leistungen/opendata/help/stationen/sws_stations_xls.xlsx).
No authentication is required.

DWD has published the station list in two layouts, and both are read. `Tabelle1` (the old one, again since 2026-12-07)
gives each station's group, kilometre and `Streckenlage`, flags the stations out of operation (they are left out) and
needs no `bufr` extra for `stations`. The seven-sheet workbook DWD saved on 2026-12-04 has no group: the rest of this
section is what `stations` does with that one. Its groups are the directories of the
[reports](https://opendata.dwd.de/weather/weather_reports/road_weather_stations/) (two capitals; `quality-assured/`
holds a day of each station and is not one), and a station's group is the directory whose reports hold it. So
`stations` reads the 12 newest dated reports of each group directory (of each family of files: about 3 hours; `LATEST`
is the newest of them again) as well, which needs the `bufr` extra too, and lists the stations of the workbook that
reported in them: **the list is the stations that reported in the last 3 hours of reports of their group.** The
directories are listed again every 5 minutes, so the window is that of the last listing; the reports never change, are
kept 12 hours and, once decoded, in the memory of the process (a fresh process decodes them again, some 5 seconds).
A station that is in the workbook and reports in no group is not listed, nor is one that reports and is not in the workbook (the log names it),
and a station that missed every report of the last 3 hours is not listed until it reports again. A station that reports
in two groups is listed with the first by name. `road_sector` (the kilometre) and `road_surroundings_type` are null for
every station, as the 2026-12-04 workbook has neither, nor does it say which stations are out of operation.

#### The source's own verdict (`source`)

The first token of `quality_flags` is the station's own verdict on the sensor of the reading (`1` suspect, `0` checked
and not suspect, null unknown; see {ref}`quality_flags <dwd-road-quality-flags>`), read from the BUFR flag table
`0 33 005`, "Quality information (AWS data)"
([WMO code and flag tables](https://github.com/wmo-im/BUFR4/blob/master/BUFRCREX_CodeFlag_en_33.csv), read 2026-11-02),
whose bits say: Wind data suspect, Air temperature data suspect, Humidity data suspect, Ground temperature data
suspect, Visibility data suspect, Precipitation data suspect. The check `source` reads `1` for the quantities
the table names: the wind (`wind_speed`, `wind_direction`, the gusts), `temperature_air`, `humidity_relative`, `visibility`
and the precipitation (`precipitation_amount`, `precipitation_intensity`, `precipitation_type_flags`). Not read:
`temperature_surface`, which the reader maps to "Ground temperature data suspect" because the data confirms it
({ref}`quality_flags <dwd-road-quality-flags>`) while the table does not word a road surface, and `temperature_dew_point`,
which has the humidity's bit because one probe measures both; their `1` stays the station's flag. It is the one level the table words, "suspect", so `hard` nulls it, as it does the "douteuse" of
Météo-France. `0` is no verdict, null says the station ran no automated checks, and "Pressure data suspect", "Wet-bulb
temperature data suspect" and the others are quantities the network does not report.

With `plausibility={"source": "hard"}` the value is null and the token is `rejected:source,raw:<text>`; the default is
`soft`, which keeps the value and writes `1,suspect:source`, so interpolation and summaries leave it
out. The check `consistency` already leaves an air temperature that carries `1` out of its comparison with the road
surface. See [the check `source`](../../../plausibility/judging.md#the-sources-own-verdict-source).

</details>

```{toctree}
:hidden:

15_minutes.md
```
