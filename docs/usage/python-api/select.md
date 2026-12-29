---
file_format: mystnb
kernelspec:
  name: python3
---

# Select by id, name or place

Select the stations of a request, then read `stations.df` or go on to their [values](read.md).

```{code-cell}
from wetterdienst.provider.dwd.observation import (
    DwdObservationRequest,
)

request = DwdObservationRequest(
    parameters=["daily/precipitation_more"],
    start="2020-01-01",
    end="2020-01-20",
)
```

| To select | Call |
| --- | --- |
| every station | `request.all()` |
| ids of the provider | `request.filter_by_station_id(["01048", "04411"])` |
| WMO, WIGOS or ICAO ids | `filter_by_wmo_id`, `filter_by_wigos_id`, `filter_by_icao_id` |
| a name | `request.filter_by_name("Dresden", rank=3)` |
| the nearest stations | `request.filter_by_rank(latlon=(53.55, 9.99), rank=5)` |
| within a distance | `request.filter_by_distance(latlon=(53.55, 9.99), distance=30)` |
| a box | `request.filter_by_bbox(left=8.9, bottom=50.0, right=9.5, top=50.5)` |
| a region | `request.filter_by_region("Hamburg")` |
| a condition | `request.filter_by_sql("elevation > 1000")`, needs the `sql` extra |

A station appears once for each requested dataset.

## By id

```{code-cell}
request.filter_by_station_id(["01048", "04411"]).df.select(
    "station_id", "name", "region"
)
```

An id the request has no station for is left out with an `unknown-station` [warning](../warnings.md); if none
exists the result is empty. The rows come in the order of the station list, not of your ids.

## By name

The match is fuzzy: case, accents, umlaut spellings (`Koln`, `koeln`), typos and word order do not matter, and other
names of a place are known (`Munich` finds `München`).

```{code-cell}
request.filter_by_name("dresden", rank=3).df.select(
    "station_id", "name"
)
```

| Argument | Default | Meaning |
| --- | --- | --- |
| `rank` | 1 | how many stations, best first. The command line and REST API list five: pass `rank=5` for theirs |
| `threshold` | 0.8 | 0 to 1, how close a name must be. 1 keeps whole-name matches only |

For an exact name use `filter_by_sql("name = 'Cottbus'")`.

A name is searched among the stations with data in your window, so a station that closed before it is no match.
Without a window all stations are searched.

<details>
<summary>How matches are ordered</summary>

- A station is one match however many datasets it has, and two stations that share a name are two.
- A name that holds the query as whole words comes first: `Bayern` finds all four parts of Bayern. Such a match
  passes any `threshold` below 1.
- Next come stations found by another name of the place, then similar names.
- Among equally good matches ([how they are ordered](../restapi/requests.md#names)), the record in the station list
  decides: `Frankfurt` is the station that reports today, not one that stopped decades ago.
- Another name counts only for a station within 50 km of the place whose own name holds one of the place's names,
  and the query has to be a whole name of the place. `threshold=1` leaves other names out.
- The names are from [GeoNames](https://www.geonames.org) (CC BY 4.0): places of 1,000 people or more, in English,
  German and the languages of the country. Nothing is fetched.
- Names are compared with accents removed (`ä` as `a`, `ß` as `ss`) and with umlauts spelled out (`ä` as `ae`,
  `å` as `aa`); the better score counts.

</details>

## By place

```{code-cell}
hamburg = (53.551086, 9.993682)
request.filter_by_distance(
    latlon=hamburg, distance=20, unit="km"
).df.select("station_id", "name", "distance")
```

`unit` is `"km"` (default) or `"mi"`.

```{code-cell}
request.filter_by_bbox(
    left=9.9, bottom=53.5, right=10.1, top=53.7
).df.select("station_id", "name")
```

```{note}
**The rank applies while reading.** `filter_by_rank` sorts **all** stations by distance into `stations.df`. Stations
are read nearest first until `rank` of them had data, and `df_stations` of the values holds those that answered.
```

```{code-cell}
stations = request.filter_by_rank(latlon=hamburg, rank=2)
stations.values().all().df_stations.select(
    "station_id", "name", "distance"
)
```

`Options(min_coverage=0.95)` also passes over a station with too little data, as `min_coverage_by`
defines ([options](../settings.md#options)).

(filter-by-region)=

## By region

`filter_by_region` selects every station that *the source* lists under a region: a state, province, county or
canton, in its own spelling. A name search cannot answer "all stations of Hamburg"; this can. It is the source's filing, not the map: DWD files
three North Sea stations under Hamburg for `daily/kl` (`UFS Deutsche Bucht`, `UFS TW Ems`, `Nordseeboje 2`).

```{code-cell}
request.filter_by_region("Hamburg").df.select(
    "station_id", "name", "latitude", "longitude"
)
```

A region is compared whole, ignoring case, accents and whether words are joined by a hyphen or a space
(`baden wuerttemberg` finds `Baden-Württemberg`). It is not translated: `Hesse` is not `Hessen`. Several regions are
a list: `["Hamburg", "Bremen"]`. The whole station list is searched, whatever the window.

A region that is not there raises `UnknownRegionError`, which names the closest ones and up to twenty of those there
are; `known` of the error has them all.

| Error | When |
| --- | --- |
| `UnknownRegionError` | the list has no such region. It keeps `unknown`, `known` and `hints`, and says how many stations have no region |
| `NoRegionsError` | the stations of these parameters have no regions: use a name, a point or a box |
| `RegionListingIncompleteError` | a directory of the provider could not be read and may hold the region |

<details>
<summary>What a region is, by provider</summary>

| What `region` holds | Networks |
| --- | --- |
| the German state written out (`Hamburg`, `Baden-Württemberg`) | `dwd/observation`, `dwd/derived` (all its datasets but `monthly/climate_correction_factor`, whose stations have none), `dwd/phenology` (16 states; the 1 minute precipitation of `dwd/observation` has four in `Tirol`) |
| the two letters of the state | `dwd/road` (`HH`, `NW`) |
| the state or states as DWD writes them | `dwd/pollen` (`Niedersachsen und Bremen`) |
| the Hungarian county (`megye`), in Budapest the district | `hungaromet/observation` (`Győr-Moson-Sopron`, `Budapest XVIII.`) |
| the Austrian state, the Swiss canton, the Canadian province | `geosphere/observation` (`Niederösterreich`), `meteoswiss/observation` (`ZH`), `eccc/observation` (`BC`) |
| the two letters of the US state | `nrcs/snotel` (`CO`, `AK`) |
| the US state or Canadian province code | `noaa/ghcn` (`AK`, `TX`, `BC`); many stations have none |
| the département | `eaufrance/hubeau` in capitals without accents (`FINISTERE`), `meteofrance/observation` as its number (`09`, `972`) |
| the municipality | `fmi/observation` (`Helsinki`) |
| the county or province | `metno/frost` (`TRØNDELAG`), `metoffice/observation` (`cumbria`), `aemet/observation` (`ILLES BALEARS`) |
| none, the column is null | `dwd/derived` `monthly/climate_correction_factor`, `dwd/mosmix`, `dwd/dmo`, `dwd/poi`, `dwd/swsmos`, `dwd/uvi`, `dmi/observation`, `rmi/observation`, `smhi/observation`, `wsv/pegel`, `nws/observation`, `meteofrance/synop`, `chmi/observation`, `ipma/observation`, `lhmt/observation`, `ea/hydrology`, both `imgw` networks, `knmi/observation` |

</details>

## Stations and the time window

`all`, the place filters and `filter_by_region` list every station. The window matters when values are read:
a station whose list ends more than 366 days before it (732 for annual data), or begins after it, is not read, and
a `stations-outside-window` warning says so. Name the stations by id to have every listed one that began in time.

<details>
<summary>The details, and the buffer for names</summary>

- That lag is fixed. A `rank`, `interpolate` and `summarize` are not cut this way. ECCC's list starts after the
  first value of most stations, so all its stations count.
- `filter_by_name` uses a tighter rule: a station is left out if it began after the window, or ended before it by
  more than 2 days (62 for monthly, 732 for annual data). A start or end that is not published keeps the station.
- `Options(station_end_tolerance_days=...)` sets that buffer in days for `filter_by_name`; `0` compares the end
  exactly. The command line (`--station-end-tolerance-days`), the REST API and `WD_TS_STATION_END_TOLERANCE_DAYS` set it
  too.

</details>

(the-ids-of-a-station)=

## Station columns

Every provider has the same columns, not all of them filled. Besides `station_id`, a station may have:

| Column | Notation | Filled by |
| --- | --- | --- |
| `wmo_id` | five digits, `01001` | `dwd/mosmix`, `dwd/dmo`, `dwd/poi` and others, see below |
| `wigos_id` | `0-20000-0-10381` | see below |
| `icao_id` | four letters, `EDDH` | `dwd/mosmix`, `dwd/dmo`, `dwd/poi`, `fmi/observation`, `metno/frost`, `noaa/ghcn` (hourly) |

A null says the provider publishes none, not that the station has none. DWD's `station_id` is its own number, not
the WMO number.

```python
from wetterdienst.provider.dwd.mosmix import DwdMosmixRequest

mosmix = DwdMosmixRequest(parameters=["hourly/large"])
# "10381" and ["10381", "10147"] work too
mosmix.filter_by_wmo_id(10381)
mosmix.filter_by_icao_id("eddh")
# MOSMIX has no WIGOS ids; DWD's observations do
# Donaueschingen
observation = DwdObservationRequest(parameters=["daily/kl"])
observation.filter_by_wigos_id("0-276-3-11")
```

The input is brought to the column's notation first (`1001` finds `01001`). An id that cannot be one (`"abc"`,
`"ED"`) raises a `RequestError`. An id no station has is left out with an `unknown-station` warning. One id can be on
several stations.

<details>
<summary>Who fills wmo_id and wigos_id</summary>

`wmo_id`: `dwd/mosmix`, `dwd/dmo` and `dwd/poi` for the stations whose `station_id` is the number (the others carry an id of DWD's own, `A191`; but for block 99 and seven ids that WMO's register OSCAR lists for another station 100 km or more away, see `WMO_ID_CORRECTIONS` in `provider/dwd/catalogue.py`), `geosphere/observation`, `knmi/observation`, `meteofrance/synop`, `noaa/ghcn`; from the number the list publishes: `dwd/observation` (the Stationslexikon's number of the products `SY` and `MN`, 314 of its 13,779 stations; the station descriptions have none) and `dwd/derived` for the degree days, the degree hours and the soil (the stations of the other datasets have none), `aemet/observation` (`indsinop`), `dmi/observation` (`wmoStationId`, only in the blocks of Greenland, Denmark and the Faroe Islands), `nws/observation` (column 1 of the MADIS table; its station id is no ICAO code, so `icao_id` is null there), `eccc/observation`, `fmi/observation`, `metno/frost`; from a WIGOS id of the issuer 20000 (`0-20000-0-<number>`): `chmi/observation`, `meteoswiss/observation`, `rmi/observation`

`wigos_id`: `chmi/observation`, `knmi/observation`, `meteoswiss/observation`, `metno/frost`, `rmi/observation`; from WMO's register OSCAR/Surface, where the provider's `station_id` is the local part of a WIGOS id of its country's own issuer: `dwd/observation` and `dwd/derived` (`0-276-<issue number>-<Stations_ID>`), `fmi/observation` (`0-246-0-<fmisid>`) and `dmi/observation` (`0-208-0-<stationId>`, Greenland included), see [WIGOS ids of the stations](../../data/provider/dwd/observation/index.md#wigos-ids-of-the-stations)
</details>

## Columns of a provider

A provider adds the columns its station list has besides, null where the source gives none:

| Provider and network | Column | What it holds |
| --- | --- | --- |
| `chmi/observation` | `gh_id` | CHMI's own code of the station, `L3CHEB01` (the `station_id` is its WIGOS identifier) |
| `dmi/observation` | `country` | DMI's three-letter code of the country the station is in: `DNK`, `GRL` or `FRO` |
| `dwd/road` | `station_group`, `road_name`, `road_sector`, `road_type`, `road_surface_type`, `road_surroundings_type` | the road a station is on and its surroundings, as DWD's list gives them |
| `ea/hydrology` | `nrfa_id`, `rloi_id` | the station's number in the National River Flow Archive (`52017`) and its id in River Levels on the Internet (`3060`; the all-digit, then the lowest, where the listing gives two) |
| `eaufrance/hubeau` | `gauge_zero`, `gauge_zero_datum`, `site_id` | the altitude of the gauge's zero and the reference system it is given in, and the eight-character code of the hydrometric site the station is one of (`10110001` for `1011000101`) |
| `eccc/observation` | `climate_id`, `tc_id` | the seven-character Climate ID the station has in ECCC's Climate Data Online, and Transport Canada's three-letter identifier of an airport (`YVR`), which is no ICAO code |
| `imgw/hydrology` | `river`, `river_kilometer` | the river the gauge is on, with its hydrographic code as IMGW lists it (`Odra (1)`), and its position along it in kilometres, counted from the mouth |
| `imgw/hydrology` | `gauge_zero`, `gauge_zero_datum` | the altitude of the gauge's zero in metres above sea level, and the datum, which IMGW's list does not state, so it is null |
| `imgw/meteorology` | `river`, `short_code` | the river catchment the station is listed under, with its hydrographic code (`Odra (1)`), and IMGW's code of the station from `wykaz_stacji.csv` (`375`, `5409`), which is no WMO number |
| `wsv/pegel` | `river`, `river_kilometer` | the river the gauge is on, as Pegelonline publishes it (`ELBE`), and its position along it in kilometres, the waterway kilometre, which grows downstream |
| `wsv/pegel` | `gauge_zero`, `gauge_zero_datum` | the altitude of the gauge's zero and the datum it is given in |
| `wsv/pegel` | `m_i`, `m_ii`, `m_iii`, `mnw`, `mw`, `mhw`, `hhw`, `hsw` | the characteristic water levels of the gauge, in metres, converted from the unit Pegelonline lists them in, as `stage` is by default |
