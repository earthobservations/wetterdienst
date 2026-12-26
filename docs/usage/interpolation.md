---
file_format: mystnb
kernelspec:
  name: python3
---

# Interpolation & Summary

Weather stations rarely sit exactly where you need data. Wetterdienst offers two ways to
derive a time series for an arbitrary location from the surrounding station network:

- **Interpolation** — estimate values *at your exact coordinates* by combining the nearest
  stations with a spatial interpolation method. Use this when you want a physically
  plausible value for a point with no station.
- **Summary** — stitch together the *single closest available* station value at each
  timestamp, walking outwards through nearby stations to fill gaps. Use this when you want
  the most complete real-measurement series near a location, rather than a computed blend.

Both features work with the observation request of any provider, not only DWD's (see
[Supported parameters](#supported-parameters)). A summary works with the plain install. Only
interpolation needs the `interpolation` extra (`scipy`, `shapely`, `utm`):

```bash
pip install "wetterdienst[interpolation]"
```

## Interpolation

The stations around your latitude and longitude are read nearest first, out to
[the search radius](#the-search-radius), and each timestamp is interpolated from four of them that surround the
point: the first such group, nearest first, in which all four have a value at that time. That need not be the four
closest stations, which may all lie on one side of the point, or have a gap.

The method is linear within a triangle (`LinearNDInterpolator` of scipy). The four stations make triangles, and only
the three corners of the one the point lies in count: the value is their weighted mean, the weight of a corner being
the greater the nearer the point is to it. The fourth station has the weight 0, though it is listed in
`taken_station_ids` and counts in `distance_mean`. A station within `geo_use_nearby_station_distance` (1 km) of the
point that has a value answers alone.

The graphic below shows values of the parameter ``temperature_air_mean_2m`` from multiple
stations measured at the same time. The blue points represent the position of a station and
include the measured value. The red point represents the position of the interpolation and
includes the interpolated value.

![interpolation example](../assets/interpolation.png)

Values represented as a table. The figure and the table are an illustration of a request for the daily mean air
temperature of 2022-01-02 at 50.0 N, 8.9 E. They are in kelvin, as the library returned temperatures when they were
made, and their readings are not those the DWD files hold today: the default unit is `degree_celsius` now (see
[Units](units.md)), and the same request answers `8.2`, `7.9`, `8.2` and `7.6` for the stations 02480, 04411, 07341 and
00917 and `8.0` for the interpolated value. The illustration:

| station_id | resolution | dataset         | parameter               | timestamp                 | value  |
|------------|------------|-----------------|-------------------------|---------------------------|--------|
| 02480      | daily      | climate_summary | temperature_air_mean_2m | 2022-01-02 00:00:00+00:00 | 278.15 |
| 04411      | daily      | climate_summary | temperature_air_mean_2m | 2022-01-02 00:00:00+00:00 | 277.15 |
| 07341      | daily      | climate_summary | temperature_air_mean_2m | 2022-01-02 00:00:00+00:00 | 278.35 |
| 00917      | daily      | climate_summary | temperature_air_mean_2m | 2022-01-02 00:00:00+00:00 | 276.25 |

The interpolated value looks like this:

| resolution | dataset         | parameter               | timestamp                 | value  |
|------------|-----------------|-------------------------|---------------------------|--------|
| daily      | climate_summary | temperature_air_mean_2m | 2022-01-02 00:00:00+00:00 | 277.65 |

Pass your target coordinates as `latlon` to `.interpolate()`:

```{code-cell}
---
mystnb:
  number_source_lines: true
---
import datetime as dt
from wetterdienst.provider.dwd.observation import DwdObservationRequest

request = DwdObservationRequest(
    parameters=("hourly", "temperature_air", "temperature_air_2m"),
    start=dt.datetime(2022, 1, 1),
    end=dt.datetime(2022, 1, 20),
)
values = request.interpolate(latlon=(50.0, 8.9))
df = values.df
df
```

A station id that no station has is a `StationNotFoundError` (a 404 over REST). For `noaa/ghcn` daily, whose list for
some of the parameters holds only the stations that have one of them, a station that exists but has none of the
requested parameters is a `StationLacksParametersError` (a `RequestError`, a 400 over REST, `request-refused`) that
names the parameters: change them, not the id. A station with no data in any element (no line in NOAA's inventory) is
not found, as for the whole dataset. For `dwd/observation`, `dwd/derived` and `hungaromet/observation`
the lookup of the stations can go without a directory of the provider's server that came back empty or missing, or has no
description of its stations: a station that only it lists is then not found, and the id may be one. That is a
`StationListingIncompleteError` (an `UpstreamError`, a 502 over REST, exit 1 on the command line) that names the
directory; try again later. An empty or missing directory says nothing of its stations, so any id the lookup does not
find gets it; a directory with files and no description names its stations in its file names, so only an id among
them does, and any other id is the usual `StationNotFoundError`.

Instead of a latlon you may alternatively use an existing station id for which to
interpolate values in a manner of getting a more complete dataset:

```{code-cell}
---
mystnb:
  number_source_lines: true
---
import datetime as dt
from wetterdienst.provider.dwd.observation import DwdObservationRequest

request = DwdObservationRequest(
    parameters=("hourly", "temperature_air", "temperature_air_2m"),
    start=dt.datetime(2022, 1, 1),
    end=dt.datetime(2022, 1, 20),
)
values = request.interpolate_by_station_id(station_id="02480")
df = values.df
df
```

### Which stations an answer was made from

The stations an answer is made from can differ from one timestamp to the next: one has a gap, another stops
reporting for good, a nearby one answers on its own when it has a reading and the stations around the point take
over when it has not. So every row says which stations it was made from, and the stations are listed apart from the
rows, with how far they are:

| Where | Interpolation | Summary |
|-------|---------------|---------|
| Every row | `taken_station_ids`, the stations the value was calculated from, and `distance_mean`, the mean of their distances in km | `taken_station_id`, the station the value was taken from, and its `distance` in km |
| The stations, once per dataset | `distance` in km, and `elevation_difference` in m | the same |

The stations of a row are the ones that gave a value at its timestamp and went into the answer, not the ones that
were candidates: a station with no reading at that timestamp is not in the row, however near it is. A row made from
one station only is a nearby station, within `geo_use_nearby_station_distance`, that answered alone: an
interpolation is made from four stations otherwise (of which three count, see [Interpolation](#interpolation)). A row with no value names no station. A summary takes the
first reading of the nearest station that has one, and a row names that station.

The list does not grow with the length of the window: a station is listed once however many rows name it, but once
for each dataset of the request, as the stations of a request always are (see below). That is the list of the stations
of the request, so it says where each one stands, not which of them gave which value: the ids in the rows decide
that. A summary of `temperature_air` and `wind_speed_mean` can list a station under both datasets though only the rows
of the wind name it. The stations listed are those some row of the answer was made from, and a result cut down afterwards
(`--sql-values` of the command line, `filtered_by_date` or `filtered_by_sql`) lists those some row that is left was made from:
two rows from 00001 list 00001, and a cut to no row lists no station. A station is still listed under every dataset
of the request, as above. Ask for them with `with_stations=true` (REST API and
MCP), `--with-stations` (command line) or read `result.stations.df` (Python), and look the stations of a row up by
their ids. An interpolation for 50.0 N, 8.9 E at 450 m, in which the nearby station 00001 reports at 00:00 and 03:00
only, and no station reports at 04:00:

```json
{
  "stations": [
    {"station_id": "00001", "latitude": 50.003, "longitude": 8.9, "elevation": 460.0, "name": "Station 00001",
     "distance": 0.33, "elevation_difference": -10.0},
    {"station_id": "00002", "latitude": 49.97, "longitude": 8.855, "elevation": 100.0, "name": "Station 00002",
     "distance": 4.63, "elevation_difference": 350.0}
  ],
  "values": [
    {"timestamp": "2021-02-01T00:00:00.000000+00:00", "value": 5.065, "distance_mean": 0.33,
     "taken_station_ids": ["00001"]},
    {"timestamp": "2021-02-01T01:00:00.000000+00:00", "value": 5.9844, "distance_mean": 4.77,
     "taken_station_ids": ["00002", "00003", "00004", "00005"]},
    {"timestamp": "2021-02-01T04:00:00.000000+00:00", "value": null, "distance_mean": null,
     "taken_station_ids": []}
  ]
}
```

The mean distance of a row is the mean of the distances its stations are listed with, to rounding. (Abridged: four
more stations, the members every row and station has, and the other rows.)

`distance` is how far the station is from the point asked about, or from the station named as the point, in km: the
number the distances of the rows are made of. The stations have a row for each resolution and dataset a station is
listed for, as ever, and a station several of them list has the same distance and elevation difference in each.

**Elevation.** With an elevation for the point, a station's reading of a quantity that falls with height (29
parameters: air temperature, the dew points and the pressures at station height; the
[parameter glossary](../data/parameters.md) says for each how) is brought to that elevation before it is used, see
[Elevation](#elevation). `elevation_difference` is the elevation of the point less the station's own, in metres, so
that a station 350 m below the point has its air temperature lowered by 350 m times the rate (0.65 K per 100 m) and
its pressure by about 4 %, and one above it raised. The point has an elevation
when `elevation` is given, and when it is named by a station (`station`, `interpolate_by_station_id`), which answers
at the station's own elevation unless told another. Otherwise nothing was corrected and the difference is null, as it
is for a station whose elevation is not known (a quantity that falls with height leaves such a station out) and for
GHCN's 0.0, which is no elevation. The other quantities are not corrected whatever it says. The correction itself is
not reported per row: it is the same for every row of a station, so it follows from the station's difference and the
rate, and for a pressure from the two elevations. The answer says it once: its `metadata.request` has `elevation`, the elevation the values were made at (`null`
for none), and `elevation_corrected`, the parameters that were brought to it (the headers `X-Wetterdienst-Elevation`
and `X-Wetterdienst-Elevation-Corrected` of a CSV); a file written with `with_metadata=True` has them in its block.

**Files.** A CSV, a spreadsheet or another file of the rows holds no list of records, so it holds what the rows
have: a station id, or the ids of an interpolation joined by commas in one field (`00002,00003,00004,00005`), and
the distance. The distances of the stations are in the table of the stations, which the result writes as a file of
its own: `result.stations.to_csv()` or `result.stations.to_target(...)`, which has the `distance` and
`elevation_difference` columns in a CSV, a spreadsheet and the other table formats such as Parquet. The JSON of the
answer holds both, and so does the `stations` of the feature in its GeoJSON, which always lists them; the GeoJSON of
the stations alone (`result.stations.to_geojson()`) has the properties of a station, not these two.

### What the source left out

An interpolation and a summary read the stations around the point nearest first, as candidates, and stop once they have
enough. A station can lose something on the way: the provider lets a file go (a refused or failed download, a file
withdrawn since the listing, a maintenance page, a file that would not parse, a directory found empty), so its values
may be missing; the provider leaves out the dates of another series of the source (`metno/frost` keeps two series of a
precipitation sum, a temperature extreme or a mean temperature, and a date only the other one has would be a value of
another window under the parameter's name), or, at `metoffice/observation`, a day of its daily
`temperature_air_max_2m` or `temperature_air_min_2m` for which the source has only one of the two 12 hour windows; the
values of a day, month or year that has not closed yet are left out (`metno/frost` and
`dmi/observation` serve them unmarked, and an estimate cannot carry the `completeness:Incomplete` mark that `values`
puts on a partial month or year), as is the Met Office's 1 January after the last MIDAS Open release, whose rest
the next release brings; or a hard [plausibility check](../data/plausibility.md) rejects a value, which the estimate then
does not use (a value a soft check flags is left out in every mode and is not told). None is a station without a
reading, and the estimate is made from the other stations and the other values all the same. The answer says so once,
with a `source-data-left-out` warning: how many of the stations read were affected, by which cause, and the first ten
of them in `stations`. It is one warning however many stations or causes there are, a station is counted once, and none
is told for a station on its own. The station the walk reads to find that it is done and does not use is not counted.
The warning names the cause of a file and advises by it as `file-skipped` does: a download, a page or a directory may
be there later (try again); a refused download or a file that would not parse mostly is not (a retry gets the same:
report it to the provider). A date of another series or of half a window is never there, except the one day that the
next release completes (`metoffice/observation`: 1 January after the last MIDAS Open release); a window that had
not closed, that day included, comes back once it has (ask again then, or end the window before the current period). `values` tells the
first three causes with `file-skipped` (which names the cause of each file and advises by it as this warning does),
`other-window-left-out` and
`window-not-closed`, and the fourth with `rejected-by-plausibility`; the
[warning codes](warnings.md) say what each code carries. In
Python, read it with `begin_response()` and `recorded_warnings()` from `wetterdienst.util.response_warnings`, or as a
log line.

### Supported parameters

Interpolation is only meaningful for parameters whose fields vary smoothly in space. Which
parameters those are is declared per parameter in the
[parameter glossary](../data/parameters.md), which says for each name whether it can be
interpolated and out of how far stations may be drawn, which follows from how strongly the
quantity is correlated in space — see [the search radius](#the-search-radius) below.

`interpolate` and `summarize` have a list of their own, because they do different things with the
stations. An interpolation blends them, and a blend has no meaning for a value that has none between
two stations. A summary takes the value of the nearest station and blends nothing, so it can answer
more.

**Interpolated** (and summarized too) are the quantities that vary smoothly between stations:
temperature, pressure, humidity, wind speed, radiation, precipitation, snow depth, visibility.

**Summarized only** are the values that are no blend of anything but are meaningful at the nearest
station, which `summarize` returns as the station reports it, rounded as `values` rounds it and
never averaged:

- **Categories and codes of the weather**: `precipitation_form`, `precipitation_index`,
  `precipitation_type_flags`, `weather_significant*` and `weather_last_6h` (the forecast codes),
  `visibility_index` and `soil_state_index`. The codes of weather, precipitation and visibility reach as
  far as precipitation does (the heterogeneous distance, scaled by the resolution), `soil_state_index`
  as far as a temperature.
- **Counts**: `count_days_*` (frost days, days of rain of at least 1 mm, ...), `count_weather_type_*` and
  `count_hours_cooling_degree`: the station's own count of the period.
- **Dates of phenology**: `phenology_*`, DWD's `Jultag` as it is given, with the caveats of
  [its reading](../data/provider/dwd/phenology/index.md). Nothing is converted into a day of the
  year, and, like every quantity that does not fall with height, it gets no elevation correction.
- **The highest UV index of the day** (`uv_index_max`).

**Neither covers** what says nothing about the point when it is taken from a station elsewhere,
however near that station is:

- quality marks, which are no quantity (they are the `quality_flags` column of `values`);
- the error or uncertainty of a station's own reading or forecast (`error_absolute_*`,
  `*_uncertainty`): taken from the nearest station it would read as the error of the summary;
- quantities of one body of water (discharge, stage, water temperature, groundwater, waves,
  flow) and of a road (`road_surface_condition*`): the nearest gauge of another river says nothing
  about this one;
- the layers of a station's own sky or ground (`cloud_*_layer1` ... `4`, `frozen_ground_layer_*`,
  `thawing_thickness_*`), where no layer is a null, which a summary would read as "take the next
  station's";
- wind directions (`wind_direction*`): a blend of 350° and 10° gives south, so no interpolation, and a
  provider nulls the direction of a calm, which a summary would read as "take the next station's" and
  answer with a bearing from a station further out;
- events and codes a source writes only where they happened or where something was reported
  (`weather_type_*`, the `count_days_multiday_*` of NOAA GHCN, the observed `weather`, `weather_past`
  and `weather_secondary_past`), where a null is "none here" and a summary would read it as "take the
  next station's";
- the classes of pollen load (`pollen_load_*`), which are given for regions that have no position,
  so no station is nearest to a point;
- values computed from the station's position or kept for the record (`sun_zenith_angle`,
  `true_local_time_offset`, `count_days_valid_*`, `count_days_in_month`, `count_hours_in_month`, the
  `*_measurement_method` codes, `climate_correction_factor`);
- a running total since a date of the source's own (`precipitation_amount_water_year`, the total
  since 1 October), which is read by its differences: a summary takes the next station's total
  wherever the nearest one has a gap, so the series would jump between two stations' totals;
- the soil temperatures of an unrecorded cover (`temperature_soil_*_unknown_*`), the wetness of
  leaves and the optical density of a cloud, which are left out as an interpolation leaves them: a
  name can be added to a list later, and one that is taken away is a break.

The [parameter glossary](../data/parameters.md) says for each name whether it is interpolatable
or summarizable, and the table is the one place the two lists come from. A request whose
parameters are all outside the list of the estimate is answered empty with a
`parameter-not-estimated` warning before any station is listed, ranked or read (the REST API and the
tools do not count its rows or stations against their limits either); where only some are, the
rest is answered and the warning names those left out. An `interpolate` that leaves out a parameter
a summary covers says so: it names `summarize` for it.

For the zero-inflated parameters — precipitation and fresh snow, which are zero whenever
nothing fell — interpolation additionally thresholds on occurrence: whether each station
recorded something (1) or nothing (0) is interpolated as the value is, and the value is set
to zero where that comes out below 0.5, so that a station with rain and a station without do
not average into a drizzle that fell nowhere.

### Elevation

Air temperature falls with height — about 0.65 K per 100 m, a dew point about 0.2 — so stations at
different altitudes say different things about the same weather. Interpolating them as they come
fits that vertical difference as though it were horizontal: around Garmisch the stations within
40 km span 630 m to 2956 m, which is 15 K of it, and around Frankfurt, with the Taunus beside the Main,
they span 100 m to 822 m, or 4.7 K. Pressure at station height falls by about 1 hPa per 8 m, so the stations around
Garmisch read some 250 hPa apart at one and the same time.

Give the point an elevation in metres above sea level and each station's readings are brought to it
before they are used:

```python
request.interpolate(latlon=(47.48, 11.06), elevation=1500)   # on the mountain
request.interpolate(latlon=(47.48, 11.06), elevation=200)    # in the valley
```

`summarize` takes the same argument, where it matters more still: a summary answers with one
station's reading rather than a blend, so nothing softens the difference in altitude.

`interpolate_by_station_id` and `summarize_by_station_id` answer at the named station's own
altitude unless told another one. Naming a point by a station names its elevation as well, and it is
the one case where the elevation is known without being given. For the reading uncorrected, pass
the station's coordinates to `interpolate` instead.

Which quantities are corrected is declared per parameter, alongside whether it can be interpolated
at all: the air temperatures measured at 2 m, the dew points and the pressures at station height
(`pressure_air_site` and its `_mean`, `_max` and `_min`). Not the readings taken at 5 or
10 cm, which are made in the air but governed by the ground radiating beneath them, nor anything
measured in or on the ground. Nor the other pressures: a pressure reduced to sea level
(`pressure_air_sea_level*`, and `pressure_air_site_reduced`, the altimeter setting) does not depend on the station's
height, a change of pressure (`pressure_air_site_delta_last_3h`) is no pressure at a height, and the pressure of water
vapour is a measure of humidity. A
station whose own elevation the provider does not report is left out of an answer about an elevation
rather than contributing at its own altitude while its neighbours are moved. So is a station of
`noaa/ghcn` whose elevation is 0.0: GHCN writes 0.0 for a station it knows no elevation of (54 of
its 271 hourly stations at 0.0 stand between 150 and 4,329 m), so an elevation of exactly 0.0 is
none there, unless the other resolution's list of the station, where the request names both, gives
a height. A station named as the point (`*_by_station_id`) at 0.0 asks without an elevation. The
stations frame keeps the 0.0 as GHCN writes it, and a 0.0 of any other provider, a coast, is a
height like any other. For a pressure, an elevation outside -500 to 9000 m is no height: a station with one is left
out (the list of stations still gives its `elevation_difference` from the number listed), a station named as the point
with one gives no elevation where a pressure is asked for, and a request for a station pressure at a point with one is refused (`RequestError`, a 400 over REST).

Where that leaves a parameter with no station at all — every station of a few providers reports no
elevation, FMI's, IPMA's and the Environment Agency's among them — the request is refused rather
than answered empty, and `NoStationsWithElevationError` names it. Where every quantity asked for
falls with height, enough stations stand near the point for their elevations to have mattered, and
none of them reports one, that much is settled off the station list alone, without downloading a
reading. Ask for such a quantity beside one that does not fall with height and the readings are
fetched for the second, the first being named once the answer is in.

A parameter that kept some stations and still answered nothing is named in the log rather than
raised. Whether the stations it lost would have completed the four an interpolation wants is not
something a count can say — they may not have surrounded the point either — and the readings that
are there stay with the caller either way.

Asking by coordinates and without an elevation takes each station's readings as they came. A request
named by a station id answers at that station's own elevation, so it has no form that asks about no
elevation at all: pass the station's coordinates to `interpolate` for that. Over the REST API both
endpoints report the refusal as a 400, and the CLI prints it without a traceback.

Left out, nothing is corrected. The elevation cannot be taken from the stations themselves: one
derived from the same linear interpolation cancels out of the correction exactly, leaving the
result unchanged, so it has to come from the caller.

#### Pressure

A temperature or a dew point is moved by its rate. A pressure is multiplied by the ratio of what the
[standard atmosphere](https://en.wikipedia.org/wiki/International_Standard_Atmosphere) has at the two elevations (the
barometric formula), which holds in any unit of pressure. The air above a station is warmer or colder than the
standard atmosphere, so the further a reading is moved, the further off it can be. No temperature is read for it:
a request for pressure reads pressure alone. The reading is moved from the elevation the station list states, which is
the ground's: a barometer mounted higher or lower (16 m at the Col du Grand St-Bernard of MeteoSwiss) is off by about
1 hPa for every 10 m.

Measured by bringing the hourly pressure of a MeteoSwiss station to the height of another one at most 40 km away and
comparing it with what that one read, for winter (December 2022 to February 2023) and summer (June to August 2023).
The difference of the two also holds what the weather does over those kilometres. The mean error, and the error 95 % of
the hours stay within, in hPa:

| Height difference | Winter | Summer | As read, not brought to the height |
|---|---|---|---|
| below 100 m | 0.6 (2.1) | 0.5 (2.0) | 5 |
| 100 to 300 m | 1.1 (4.8) | 1.3 (5.7) | 21 |
| 300 to 600 m | 1.5 (3.4) | 1.8 (3.7) | 49 |
| 600 to 1000 m | 2.2 (5.3) | 3.2 (6.2) | 84 |
| 1000 to 1500 m | 2.9 (7.0) | 5.1 (9.1) | 129 |
| 1500 to 2000 m | 4.2 (10) | 6.3 (11) | 176 |
| over 2000 m | 5.6 (14) | 8.1 (16) | 235 |

The correction is far better than none at every difference. Beyond some 1000 m it is off by several hPa, as much as
a change of the weather, so it then tells the level of the pressure and not much about small differences from one day
to the next. An interpolation of the same station from the stations around it (the point at its height) was off by
1.6 hPa on average in winter and 2.4 hPa in summer. Where all stations are within a few hundred metres of one another,
as around Berlin, it was off by 1.3 hPa. A pressure reduced to sea level needs no elevation and is what to ask for to
compare places.

### The search radius

How far a station may sit from the target point to still be used depends on how quickly the
quantity decorrelates in space, so two radii carry that decision:

| Option                                  | Default | Applies to                                                                                                                                                                    |
|-----------------------------------------|---------|-------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| `geo_station_distance_homogeneous`      | 40 km   | quantities that vary slowly across a region: air, soil, concrete, dew-point, wet-bulb and surface temperatures, humidity, wind speed and gust, air pressure, cloud cover, sunshine and radiation, soil moisture, evapotranspiration and evaporation, accumulated snow depth and the forecast probabilities |
| `geo_station_distance_heterogeneous`    | 20 km at hourly resolution | quantities that decorrelate within a few tens of kilometres: precipitation in all its variants, new snow per period and visibility |

Which of the two a parameter belongs to is declared per parameter; the
[parameter glossary](../data/parameters.md) names the radius for every parameter. Changing a
radius moves every parameter of its kind at once. They are options of the request, given as
`options=Options(...)` or as a dict:

```python
from wetterdienst import Options

# reach further for the smooth fields, and keep precipitation closer than the default 20 km
options = Options(
    geo_station_distance_homogeneous=60.0,
    geo_station_distance_heterogeneous=15.0,
)
```

Single parameters are overridden on top of the two, keyed by canonical parameter name:

```python
options = Options(geo_station_distance={"precipitation_amount": 25.0})
```

All three are settable from the environment as well, as any other option is; the variables keep
their `WD_TS_` prefix:

```bash
export WD_TS_GEO_STATION_DISTANCE_HOMOGENEOUS=60
export WD_TS_GEO_STATION_DISTANCE_HETEROGENEOUS=15
export WD_TS_GEO_STATION_DISTANCE='{"precipitation_amount": 25}'
```

A key that is not a canonical parameter is rejected rather than kept and never read, so a typo no
longer leaves the parameter you meant at its default radius without saying so, and a negative
distance is rejected too. A radius set for a parameter that is neither interpolated nor summarized is a
warning: the name is real, but both skip the parameter before the distance is ever compared. A
radius for one that only a summary covers (`precipitation_form`, `uv_index_max`) is read by
`summarize` and is no warning.

A name that was renamed in one dataset only (`wind_speed`, which is `wind_speed_mean_last_10min` in
the hourly data of several providers) is still a canonical parameter of the datasets that keep it,
so it is accepted as a key and sets the radius of those. Key the new name to set the radius of the
renamed parameter.

#### The heterogeneous radius follows the resolution

A quantity that decorrelates fast in space does so less the longer it is accumulated. Gauge studies
put the correlation length of precipitation at roughly 8 km over ten minutes, 27 km over three
hours and 33 to 94 km over a day, the upper end for the stratiform rain that dominates
north-western Europe. One number cannot serve both ends of that, so the heterogeneous radius is
multiplied by a factor that depends on the resolution of the request:

| Resolution                                            | Factor | Radius |
|-------------------------------------------------------|--------|--------|
| `1_minute`, `5_minutes`, `6_minutes`, `10_minutes`, `15_minutes` | 0.75   | 15 km  |
| `hourly`                                              | 1.0    | 20 km  |
| `6_hours`, `subdaily`                                  | 1.5    | 30 km  |
| `daily`                                               | 2.0    | 40 km  |
| `monthly`, `annual`                                   | 2.0    | 40 km  |

The table stops widening at 2.0 rather than following the correlation length up. Past a day, what
binds is terrain and not correlation: `apply_interpolation` works on UTM x/y and never reads station
elevation, so 40 km is as far as it may reach in complex ground. That is the same bound the
homogeneous radius is held to, which is why the two meet at `daily` with the defaults --
precipitation is more orographically driven than temperature, not less, so it does not get to reach
farther.

The homogeneous radius does not scale at all. Terrain does not care how long a quantity was
accumulated for, and daily temperature stays correlated over hundreds of kilometres either way.

The fine end stops short of the correlation length on purpose: interpolation needs four surrounding
stations, and even the DWD network rarely has four rain gauges within 8 km of a point, so 15 km is
as tight as still answers at all.

The factors are an option like the radii are, keyed by resolution:

```python
options = Options(geo_station_distance_resolution_factors={"10_minutes": 1.0})
```

```bash
export WD_TS_GEO_STATION_DISTANCE_RESOLUTION_FACTORS='{"10_minutes": 1.0}'
```

That one searches the full 20 km at ten minutes rather than 15.

Resolutions left out keep their factor, so the option stays the list of departures rather than all
eleven, and a resolution that does not exist is rejected the way an unknown parameter name is.
Setting every factor to 1.0 turns the scaling off.

The factors are plain multipliers of `geo_station_distance_heterogeneous`, so every kilometre
added to that option moves every resolution with it: raise it to 30 km and the table reads 22.5,
30, 45, 60. Nothing clips it back. The terrain bound the factors encode is a judgement about the
default radius, and a user who changes that radius has made their own.

The factors are set in Python or in the environment only. The two radii and the per-parameter
overrides are also options of the CLI and the REST API, as shown below, but the factors have no
flag or query parameter there.

To ask what a request will actually use, rather than reading it off the table:

```{code-cell}
---
mystnb:
  number_source_lines: true
---
from wetterdienst import Options

options = Options()
{
    resolution: options.geo_station_distance_for("precipitation_amount", resolution)
    for resolution in ("10_minutes", "hourly", "6_hours", "daily", "monthly")
}
```

The same question for a homogeneous parameter answers 40 km at every resolution, and for a
parameter that is neither interpolated nor summarized the radius is never consulted at all. A
category or a count that a summary covers has the radius of its class: the shorter, resolution-scaled
one for precipitation, fog and visibility, the longer one for a date or a count of
temperature days.

To turn the scaling off altogether, flatten every factor:

```{code-cell}
---
mystnb:
  number_source_lines: true
---
from wetterdienst.metadata.resolution import Resolution

flat = Options(
    geo_station_distance_resolution_factors=dict.fromkeys((resolution.value for resolution in Resolution), 1.0),
)
{
    resolution: flat.geo_station_distance_for("precipitation_amount", resolution)
    for resolution in ("10_minutes", "hourly", "daily")
}
```

A radius written out per parameter in `geo_station_distance` is used exactly as given, at every
resolution -- a number you wrote means that number.

```{note}
Tightening the fine end is the one direction that can turn a request that used to answer into an
empty one: the interpolation needs four surrounding stations, and 15 km may not reach four of them
in a sparse network. The log says which stations were dropped as too far away; raising the factor
for that resolution, or the radius for that parameter, brings them back.
```

```{note}
`Options` are frozen: assigning to one of them raises an error, and `options.replace(...)` gives a
changed copy that is validated as a new instance is, the two radii, the factors and the
per-parameter `geo_station_distance` alike. A request takes its options when it is constructed --
a dict is validated then, not when `.interpolate()` or `.summarize()` is called, and an `Options`
object it is handed is used as it is -- so build the request with the options you want.
```

The example below widens the radius for precipitation to 25 km:

```{code-cell}
---
mystnb:
  number_source_lines: true
---
import datetime as dt
from wetterdienst import Options
from wetterdienst.provider.dwd.observation import DwdObservationRequest

options = Options(geo_station_distance={"precipitation_amount": 25.0})
request = DwdObservationRequest(
    parameters=("hourly", "precipitation", "precipitation_amount"),
    start=dt.datetime(2022, 1, 1),
    end=dt.datetime(2022, 1, 20),
    options=options,
)
values = request.interpolate(latlon=(52.8, 12.9))
df = values.df
df
```

### When the answer is empty or null

Four things leave an interpolation or a summary with no value, and only the second and third are about the radius.

- **The parameter is not one the estimate covers** ([Supported parameters](#supported-parameters): the two have
  their own lists). A category such as `precipitation_form`, a count of days or a phenology date is no
  quantity to blend, so an interpolation leaves it out, where a summary answers it with the nearest station's value;
  a river's stage or the error of a station's own reading is left out of both. The walk skips it: the answer has no
  rows for it, and is empty where every parameter asked for is one (a 200, not an error), which is told before any
  station is ranked or read. One `parameter-not-estimated` warning names every such parameter of the request, a
  dataset asked for whole included (`daily/kl` names those of its parameters that are left out), and an
  interpolation names `summarize` for those a summary covers. No distance or window changes it: ask `summarize`
  where the warning says so, or `stations` for the stations near the point, then `values` for the parameter.
- **No station of a dataset with a record in the window is within the radius** of a parameter. The ranking finds none,
  nothing is read and the answer has no rows for it: an empty `values`. The answer carries a `no-station-within-distance` warning, for each
  parameter (those of a dataset with the same radius in one): the radius that was used and the option that set it
  (`interpolation_station_distance_homogeneous`, `..._heterogeneous` or the per-parameter `interpolation_station_distance`,
  `summary_` for a summary; `geo_station_distance*` of `Options` in the library), the nearest station of the station
  list with a record in the window and how far it is, and the value of the option that reaches it. The list does not
  say that station has a value of the parameter, so a wider radius is not sure to give one. Nothing more is read to find
  it. Where no station of the list has a record in the window the text says so and suggests no radius (another window
  is what helps); where the radius is the option times a resolution factor of 0 no value of the option reaches a
  station, and it says that. Every surface (the library, the command line, REST and the tools) ranks and counts only the
  stations of the datasets of the parameters the estimate covers whose list record reaches the window (its end is not before the window by more than the
  `station_window_end_buffer` of the request, 2 days up to daily resolution), so a station in reach whose record ended
  before the window is not counted and not named. A network whose list cannot say who has data (ECCC) is not cut.
- **Stations were found, and no four of them surround the point** (an interpolation only; a summary takes the nearest
  station's value and needs no station around the point). The answer has a row for every timestamp with a null
  `value`, `taken_station_ids` empty, and a `point-not-surrounded` warning says how many stations within the radius
  gave a value, how near the nearest is, and that a wider radius may reach stations on the other side. A point at sea
  or at the edge of the network is outside the area its stations cover. It is told where a parameter has no value at
  any timestamp and the stations it took cannot surround the point; where four of them do surround it and the nulls are
  timestamps at which one of the four has no reading, nothing is said. Each parameter keeps taking stations until four of
  its own surround the point (the stations other parameters took do not count), so a parameter has the same value
  asked for alone or with others; a request reads further out only where a parameter's own stations lie on one side, or all lie
  further out than the stations that finished the others (within its own distance, it is waited for).
- **Stations in reach hold nothing for the window.** They were read, so the radius is not the cause and neither warning
  is told; the answer is empty or null, and what was left out of the readings is told as
  [above](#what-the-source-left-out) where the provider let it go.

### Other options

Three more options control which stations are drawn on (see also the
[options](settings.md#options) chapter):

| Name                            | Type  | Default | Description                                                                                                            |
|---------------------------------|-------|---------|------------------------------------------------------------------------------------------------------------------------|
| geo_use_nearby_station_distance | float | 1.0     | Distance (in km) up to which a nearby station's value is used directly instead of interpolating. Not read by a summary. |
| geo_min_gain_of_value_pairs     | float | 0.1     | Minimum gain of value pairs for an additional station to be included, to avoid using every station in a dense network.  |
| geo_num_additional_stations     | int   | 3       | Number of additional stations used regardless of the gain, to guarantee a minimum number of stations.                   |

Interpolation is still in its early stages, we welcome feedback to enhance and refine its
functionality.

## Summary

Similar to interpolation you may sometimes want to combine multiple stations to get a
complete list of data. For that reason you can use `.summarize(latlon)`, which walks
through the nearest stations and combines their data meaningfully. The figure below shows
the summarized values of the parameter ``temperature_air_mean_2m`` from multiple stations.

![summary example](../assets/summary.png)

It works with the observation request of any provider, and for individual parameters. It supports
more parameters than interpolation does, as it takes the nearest station's value and blends nothing: a
category, a count or a date as well (see [Supported parameters](#supported-parameters),
and the [parameter glossary](../data/parameters.md) for each name). It decides whether a station is close enough by
[the search radius](#the-search-radius) above, resolution scaling and all. The scaling is about how
far a measurement still says something about the target point, which is the same question here even
though nothing is blended: a daily total from 35 km away represents a place far better than a
ten-minute total from the same station does. So a daily summary reaches further than an hourly one,
and a summary at ten minutes stays closer than it used to.

```{code-cell}
---
mystnb:
  number_source_lines: true
---
import datetime as dt
from wetterdienst.provider.dwd.observation import DwdObservationRequest

request = DwdObservationRequest(
    parameters=("hourly", "temperature_air", "temperature_air_2m"),
    start=dt.datetime(2022, 1, 1),
    end=dt.datetime(2022, 1, 20),
)
values = request.summarize(latlon=(50.0, 8.9))
df = values.df
df
```

Instead of a latlon you may alternatively use an existing station id for which to summarize
values in a manner of getting a more complete dataset:

```{code-cell}
---
mystnb:
  number_source_lines: true
---
import datetime as dt
from wetterdienst.provider.dwd.observation import DwdObservationRequest

request = DwdObservationRequest(
    parameters=("hourly", "temperature_air", "temperature_air_2m"),
    start=dt.datetime(2022, 1, 1),
    end=dt.datetime(2022, 1, 20),
)
values = request.summarize_by_station_id(station_id="02480")
df = values.df
df
```

A row of a summary names the station its value was taken from (`taken_station_id`, with its `distance`), and
the stations are listed with their distance and elevation difference as for an interpolation, see
[Which stations an answer was made from](#which-stations-an-answer-was-made-from). As the first station with a
reading is taken for each timestamp, a series may be stitched together from several stations: the stations that are
listed are those some row was taken from, and a station nearer than another that has no reading at a timestamp is
passed over for it.

Summary is still in its early stages, we welcome feedback to enhance and refine its
functionality.

## Command line

Both features are also available as CLI commands. The reference location is given either by
`--station` (a station id) or by `--latitude`/`--longitude`:

```bash
# Interpolate to a coordinate.
wetterdienst interpolate \
  --provider dwd --network observation \
  --parameters hourly/temperature_air/temperature_air_2m \
  --latitude 50.0 --longitude 8.9 \
  --start 2022-01-01 --end 2022-01-20

# Summarize around a reference station.
wetterdienst summarize \
  --provider dwd --network observation \
  --parameters hourly/temperature_air/temperature_air_2m \
  --station 02480 \
  --start 2022-01-01 --end 2022-01-20
```

Both take `--elevation` in metres above sea level, which brings each station's readings to that
elevation before they are used:

```bash
wetterdienst interpolate \
  --provider dwd --network observation \
  --parameters daily/kl/temperature_air_mean_2m \
  --latitude 47.48 --longitude 11.06 --elevation 1500 \
  --start 2022-01-01 --end 2022-01-05
```

Both commands take the search radius as options, `--interpolation-station-distance-homogeneous`
and `--interpolation-station-distance-heterogeneous` (`--summary-…` for `summarize`), with
`--interpolation-station-distance` overriding single parameters as a JSON object:

```bash
wetterdienst interpolate \
  --provider dwd --network observation \
  --parameters hourly/precipitation/precipitation_amount \
  --latitude 52.8 --longitude 12.9 \
  --start 2022-01-01 --end 2022-01-20 \
  --interpolation-station-distance-heterogeneous 30 \
  --interpolation-station-distance '{"precipitation_amount": 25}'
```

`summarize` takes the same three under `--summary-…`:

```bash
wetterdienst summarize \
  --provider dwd --network observation \
  --parameters daily/climate_summary/precipitation_amount \
  --station 02480 \
  --start 2022-01-01 --end 2022-01-20 \
  --summary-station-distance-heterogeneous 15
```

A summary takes the nearest station with data anyway, so it has no `use-nearby-station-distance`
option: that of interpolation is the only one, and `summarize` refuses it as an unknown option or
parameter.

An option that is left out keeps whatever the environment and the defaults say, so a radius set
through `WD_TS_GEO_STATION_DISTANCE_HETEROGENEOUS` is not overwritten by the command. The
resolution factors are not command options -- they are set in Python through `options=`, or in the
environment, as above.

## REST API

When the [REST API](restapi.md) is running, use the `/api/interpolate` and `/api/summarize`
endpoints (examples use [httpie](https://github.com/httpie/cli)):

```bash
# Interpolate to a coordinate.
http localhost:7890/api/interpolate \
  provider==dwd network==observation \
  parameters==hourly/temperature_air/temperature_air_2m \
  latitude==50.0 longitude==8.9 \
  timestamp==2022-01-01/2022-01-20

# Summarize around a reference station.
http localhost:7890/api/summarize \
  provider==dwd network==observation \
  parameters==hourly/temperature_air/temperature_air_2m \
  station==02480 \
  timestamp==2022-01-01/2022-01-20
```

The values of both are selected or calculated by wetterdienst from the readings of one or more stations, and the
`metadata` of the answer says so: its `processing_note` adds "The values were selected or calculated from the
provider's readings." to the note every answer has (see
[response metadata](restapi/answers.md)), so a licence that asks for changes to be indicated has them said.

`with_stations=true` adds the `stations` to the JSON, each with its `distance` from the point and its
`elevation_difference` (see [Which stations an answer was made from](#which-stations-an-answer-was-made-from)); the
rows name them either way, and the GeoJSON always lists them. The command line has `--with-stations`, and the MCP tools take `with_stations` as the
endpoints do.

The radii are query parameters of their own, again per request rather than per server:

```bash
http localhost:7890/api/interpolate \
  provider==dwd network==observation \
  parameters==hourly/precipitation/precipitation_amount \
  latitude==52.8 longitude==12.9 \
  timestamp==2022-01-01/2022-01-20 \
  interpolation_station_distance_heterogeneous==30 \
  interpolation_station_distance=='{"precipitation_amount": 25}'
```

`/api/summarize` takes the same three under `summary_…`. A parameter name that is not canonical is
answered with a 400 rather than silently ignored, a negative distance with a 422, and the resolution
factors are not query parameters -- an instance scales by its own configuration.

The work of one request is bounded: a distance given is at most 200 km (five times the default of 40 km for a
parameter that varies slowly; the heterogeneous one is scaled by the resolution on top, up to twice),
`num_additional_stations` at most 20 (the default is 3) and `min_gain_of_value_pairs` more than 0, else a 422, and
the stations with a record in the window within the widest radius of the request are held to the limit of stations
of the server (100 by default, see [Limits](restapi/limits.md)), a 400 that names the distance to narrow. The Python
API and the command line take any of these. Everywhere, the search for a group of stations that surrounds the point
looks at the nearest 30 of the stations a parameter has at most (`wetterdienst.core.interpolate.MAX_STATION_GROUPS`), and where
none of their groups surrounds it takes the one group of the triangle the point lies in.
