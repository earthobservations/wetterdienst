# KOSTRA heavy rainfall

How much rain falls in a heavy rain of a given duration that comes once in so many years, for every cell of a grid over Germany.

<!-- facts -->

| key fact | value |
| --- | --- |
| Country | Germany (national network) |
| Data | Statistics of heavy rain |
| API key | not needed |
| Licence | [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/) |
| Credit line | Source: Deutscher Wetterdienst |
| In a request | `DwdKostraRequest`, `wetterdienst kostra`, `/api/v1/kostra`, MCP `kostra` |

<!-- /facts -->

## A first request

The 60 minute rain that comes once in 100 years in Berlin:

<!-- tabs -->

**Python**

```python
from wetterdienst.provider.dwd.kostra import DwdKostraRequest

result = DwdKostraRequest(latitude=52.52, longitude=13.40, duration=60, return_period=100).query()
print(result.df)
```

**Command line**

```bash
wetterdienst kostra \
  --latitude=52.52 \
  --longitude=13.4 \
  --duration=60 \
  --return-period=100
```

**REST**

```bash
curl -G "https://wetterdienst.eobs.org/api/v1/kostra" \
  -d "latitude=52.52" \
  -d "longitude=13.4" \
  -d "duration=60" \
  -d "return_period=100"
```

**MCP**

The [MCP](../../../../usage/mcp.md) tool `kostra`:

```json
{
  "latitude": 52.52,
  "longitude": 13.4,
  "duration": 60,
  "return_period": 100
}
```

<!-- /tabs -->

## What to watch for

- **Grid cells:** the values are DWD's statistics of the cell that holds the point, not measurements there.
- **Version:** `2020` is current and the default; take `2010R` only where a plan or standard names it.
- **Outside the grid** (the sea, most of the neighbouring countries) a request is an error.

## Datasets

KOSTRA comes in two versions of different age and grid; only 2020 has an uncertainty for each value.

<details>
<summary>The two versions</summary>

#### Overview

KOSTRA-DWD is the heavy-rainfall statistics of the DWD: for every cell of a grid over Germany, how much rain falls
in a rain of a given **duration** (5 minutes to 7 days) that comes once in a given **return period** (1 to 100 years).
Engineers size drains and retention basins with it. `wetterdienst` reads two **versions** of it, which a request
chooses with `version`:

- **`2020`**, KOSTRA-DWD-2020, the **current** one and the default (made from the series of about 2,000 rain gauges,
  published in December 2022), from
  [`KOSTRA_DWD_2020/tab/`](https://opendata.dwd.de/climate_environment/CDC/grids_germany/return_periods/precipitation/KOSTRA/KOSTRA_DWD_2020/tab/);
- **`2010R`**, KOSTRA-DWD-2010R, the **previous** one (the revision of KOSTRA-DWD-2010 by Junghänel et al. 2017, for
  the years 1951 to 2010; DWD's description of the data set was last edited on 2018-12-19, and the files were written
  to its server in March 2020), from
  [`KOSTRA_DWD_2010R/asc/`](https://opendata.dwd.de/climate_environment/CDC/grids_germany/return_periods/precipitation/KOSTRA/KOSTRA_DWD_2010R/asc/).
  Older plans and approvals still name it. It is a coarser grid, with durations up to 72 hours and **the depth alone**
  (the intensity is derived from it).

Use 2020 unless a plan, a standard or an approval names 2010R. An unknown `version` is refused and names the versions
there are, and the answer says which one it is from (`version` and `edition`, and the same in its `metadata` block).

KOSTRA has no time axis and no stations, so it is no timeseries network: it is a **point lookup**, as
[Storm cells](../storm_cells/index.md) are. Give a point, and get the
table of the grid cell that holds it, on every surface: `DwdKostraRequest` in Python, `wetterdienst kostra`, REST
`/api/kostra` and the MCP tool `kostra`.

| | 2020 (current, default) | 2010R (previous) |
| --- | --- | --- |
| Grid | 300 by 300 cells of 5 km, **ETRS89-LAEA (EPSG:3035)** | 79 columns by 107 rows of 8.15 km by 8.20 km, **ETRS89-LCC (EPSG:3034)** |
| Cells with values | 15,989 of 90,000 (17.8 %): Germany and a border of about 10 km | 5,405 of 8,453 (63.9 %): Germany and a border of about 10 km |
| Durations | 22: 5, 10, 15, 20, 30, 45, 60, 90, 120, 180, 240, 360, 540, 720, 1080, 1440, 2880, 4320, 5760, 7200, 8640 and 10080 minutes (7 days) | 18: the same up to 4320 minutes (72 hours) |
| Return periods | 9: 1, 2, 3, 5, 10, 20, 30, 50 and 100 years | the same |
| Files | one zipped table of 0.7 MB for each duration, 90,000 rows each, which DWD wrote in December 2022 and has not changed | one zipped table of 58 to 106 KB for each duration, 8,453 rows each, which DWD wrote in March 2020 and has not changed |
| Index of a cell | `INDEX_RC` in six digits, `105190` | `INDEX_RC` not padded, `35062` |
| Values | for each duration and return period: the depth, the intensity and the uncertainty | the depth; the intensity is **derived** from it; the uncertainty is **null** |
| Copyright | © Deutscher Wetterdienst (DWD), KOSTRA-DWD-2020 | © Deutscher Wetterdienst (DWD), KOSTRA-DWD-2010R |

The licence and the credit line are the same for both: CC BY 4.0, "Source: Deutscher Wetterdienst" (see below). The
two versions are different statistics of different data, so the same point has **different values** in them, and a
point is in a cell of each grid with a different index: neither is a correction of the other.

</details>

<details>
<summary>What a row holds, how much is read and the grids</summary>

#### What a row holds

The answer is the table of the cell, **one row for each duration and return period** (198 rows for 2020 and 162 for
2010R, or those of the `duration` and `return_period` asked for), and the cell it is of:

| Column | Is | Unit | DWD's column |
| --- | --- | --- | --- |
| `duration_minutes` | the duration of the rain | minutes | `D<minutes>` of the file |
| `return_period_years` | how often such a rain comes, on average | years | `T` of `HN_<T>A` |
| `depth_mm` | the depth of the rain (Starkniederschlagshöhe, hN), to 0.1 mm | mm (l/m²) | `HN_<T>A` |
| `intensity_l_s_ha` | the intensity (Regenspende, rN), the depth over the duration, to 0.1 | l/(s ha) | `RN_<T>A` |
| `uncertainty_percent` | DWD's tolerance, plus and minus, to 1 %. It is for the depth **and** for the intensity | % | `UC_<T>A` |

The columns are the same for every version. **KOSTRA-DWD-2010R publishes the depth alone** (`HN_<T>A`), so for it:

- `intensity_l_s_ha` is **derived by wetterdienst** from the depth and the duration, as DWD defines the intensity
  (`depth_mm / duration_minutes * 10000 / 60`, in l/(s ha), to 0.1), which is the relation DWD's tables of 2020 hold
  between their depth and intensity, in the same unit and to the same precision (the tests apply it to the stub tables
  of 2020 and get DWD's own numbers). 55.1 mm in 60 minutes is 153.1 l/(s ha). The processing note of the answer says
  that the intensity is derived;
- `uncertainty_percent` is **null** in every row: DWD's description of 2010R states one tolerance for all cells, 10 % for
  return periods up to 5 years, 15 % up to 50 years and 20 % up to 100 years, and no value per cell.

The values are DWD's own numbers: nothing is converted or calculated (but the intensity of 2010R, above), the
missing-value codes are the only thing changed. DWD writes `-99,9` (and `-99` for the uncertainty) in the tables of 2020, and `-99.9` in those of 2010R,
where it has no value, which is read as null (as `null_sentinels` reads every provider's). Of the 90,000 cells of 2020
74,011 have none, in every table alike (3,048 of the 8,453 of 2010R): a cell has all of its values or none, so a cell
without values is **refused** and no table of nulls is answered, and a cell with only some of its values missing,
which DWD does not publish, is a `MetaFileFormatError` (a 502). The uncertainty is not a
safety margin (DWD says so): it is what the method does not know, larger for the rarer rains, and it does not account
for a changing climate.

The **cell** is `index_rc`, which is DWD's name for it (see below), its `row` and `column`, the `latitude` and
`longitude` of its **centre**, which is not the point asked for (every point of the cell's 25 km² in 2020, 67 km² in
2010R, gets the same values), and its four `corners` as `[latitude, longitude]` pairs, north-west first, which a map
draws the cell with.

```python
from wetterdienst.provider.dwd.kostra import DwdKostraRequest

# the 60 minute rain that comes once in 100 years in Berlin
result = DwdKostraRequest(latitude=52.52, longitude=13.40, duration=60, return_period=100).query()
print(result.df)         # depth_mm 48.9, intensity_l_s_ha 135.8, uncertainty_percent 25.0
print(result.cell.index_rc)   # "105190"
print(result.to_json(with_metadata=True))

# every duration and return period of a cell, as a table (22 files the first time, then the cache)
table = DwdKostraRequest(latitude=48.14, longitude=11.58).query().df

# the previous version, KOSTRA-DWD-2010R: the depth alone, on its own grid
old = DwdKostraRequest(latitude=52.52, longitude=13.40, duration=60, return_period=100, version="2010R").query()
print(old.df)            # depth_mm 55.1, intensity_l_s_ha and uncertainty_percent null
print(old.cell.index_rc, old.version, old.edition)   # "35062" 2010R KOSTRA-DWD-2010R
```

```bash
wetterdienst kostra --latitude=52.52 --longitude=13.40 --duration=60 --return-period=100
wetterdienst kostra --latitude=48.14 --longitude=11.58 --duration=120 --format=csv
wetterdienst kostra --latitude=52.52 --longitude=13.40 --duration=60 --format=compact
wetterdienst kostra --latitude=52.52 --longitude=13.40 --duration=60 --version=2010R
```

```bash
http localhost:7890/api/kostra latitude==52.52 longitude==13.40 duration==60
http localhost:7890/api/kostra latitude==52.52 longitude==13.40 duration==60 version==2010R
```

A `version` DWD publishes none of (it is read in any case: `2010r` is `2010R`), a `duration` that DWD publishes no
table for in the version (5760 minutes and more are 2020's), or a `return_period` it has no column for, is refused and
names the ones there are. A point **outside the area** of the values, off the grid or in a cell without values (the sea, most of
Poland), is a `LocationOutOfRangeError`: a 400 over REST and a usage error (exit 2) on the command line, with the reason.
`format=csv` gives the table alone, and the licence and the credit line in the headers (`X-Wetterdienst-License`,
`X-Wetterdienst-Attribution`). `format=compact` gives [a text](../../../../usage/compact.md#kostra) of a header (the terms, the
version, the cell with its corners, the warnings) and one table with a row for each duration and return period, the unit in
the column name, in a fifth to three quarters of the characters of the JSON; the MCP tool answers it where a call gives no
`format`, and `DwdKostraResult.to_compact()` writes it in Python.

#### How much is read

A lookup with a **`duration` reads that one table** (0.7 MB of 2020, 58 to 106 KB of 2010R); one without reads all of the
version's (22 of 2020, 15 MB; 18 of 2010R, 1.4 MB), which are fetched at once. The files never change, so the cache
keeps them for a week. Measured on a laptop, from DWD's server, for 2020:

| Lookup | First time | From the cache |
| --- | --- | --- |
| one duration | 0.3 s | 0.02 s |
| the 22 durations | 2 s | 0.2 s |

Ask for the duration you need. The first lookup of a duration also serves every other cell: the cache holds the table,
not the cell.

#### The grids

Each version has a grid of its own, which is declared once (`grid.py`: the projection, the number and the size of the
cells, where the grid begins, how `INDEX_RC` is written) and found by the same code, and a version of its own
(`metadata.py`: where its tables are and how they are laid out, its durations and return periods, the columns it
publishes, its missing-value codes and its credit line): the version DWD publishes next is one more declaration, and
a new grid on a projection written here is one more.

##### KOSTRA-DWD-2020

DWD describes the grid in its [Anwendungshilfe zu KOSTRA-DWD-2020](https://www.dwd.de/DE/leistungen/kostra_dwd_rasterwerte/kostra_dwd_rasterwerte.html)
(section 4, "Geografischer Bezug") and in `KOSTRA-DWD-2020_geog_Bezug.xlsx` beside the tables:

- the reference system is **ETRS89-LAEA, EPSG:3035** (the Lambert azimuthal equal-area projection on the GRS80
  ellipsoid, centred on 52 N, 10 E), with the lower left corner of the grid at 3,600,000 / 2,300,000 and cells of
  5,000 m (the header of the ASCII grids says the same);
- `INDEX_RC` is `(row * 1000) + column`, in six digits (`zzzsss`: `000001` is row 0, column 1; `105190` is row 105,
  column 190), with the **row counted from the north** and the column from the west.

`wetterdienst` projects the point itself (the projection is written out, no `pyproj` is needed) and finds the cell by
its position in that grid. It was checked against DWD when it was written:

- the **centres of all 90,000 cells** of `KOSTRA-DWD-2020_geog_Bezug.xlsx` are those of the grid, to 5e-9 degrees, and
  its corners too;
- every one of those centres is found in its own cell;
- the projection agrees with `pyproj` to 1e-8 m;
- the value of the 60 minute table at Berlin, Munich, Hamburg, Cologne and the Brocken is the one of DWD's ASCII grid at
  the same point, and the **whole ASCII grid of the 100 year, 60 minute depth equals the table's**, cell for cell;
- the worked example of the Anwendungshilfe, cell `160126` (Frankfurt am Main, 50.089149 N, 8.785514 E in the worksheet
  that goes with it) at 5 minutes: 11.2 mm for 5 years and 20.5 mm for 100 years (373.3 and 683.3 l/(s ha), +-10 % and
  +-12 %), is what is read.

##### KOSTRA-DWD-2010R

DWD's [description of the data set](https://opendata.dwd.de/climate_environment/CDC/grids_germany/return_periods/precipitation/KOSTRA/KOSTRA_DWD_2010R/asc/)
(`DESCRIPTION_gridsgermany_return_periods_precipitation_KOSTRA_KOSTRA_DWD_2010R_asc_en.pdf`) names the projection,
**ETRS89 Lambert conformal conic, EPSG:3034** (standard parallels 35 N and 65 N, origin 52 N, 10 E, false easting
4,000,000 and false northing 2,800,000, on GRS80), the cell size, **8.15 km by 8.20 km**, and the matrix, **79 by 107**
cells, each row going from west to east and the rows from north to south. It does not say where the grid begins:
the corner is the one that DWD's published cell centres (`KOSTRA-DWD-2010R_geog_Bezug.xlsx`, beside the tables) lie on,
which they do to a micrometre (the western edge is at 3,710,675 m, the northern edge at 3,149,247.8959 m). `INDEX_RC` is
`(row * 1000) + column` as in 2020 and **not padded** (`0`, `1`, ..., `106078`), with the row counted from the north.

It was checked against DWD when it was written:

- the **centres and the four corners of all 8,453 cells** of `KOSTRA-DWD-2010R_geog_Bezug.xlsx` are those of the grid, to
  3e-10 degrees, and every centre is found in its own cell;
- the projection agrees with `pyproj` to 1e-4 m;
- the worksheet of DWD (sheet `Bestimmung des Rasterfeldes`) works out row 68, column 24, `68024`, for 50 N, 8.7 E,
  which is what is found.

</details>

## Licence and limits

The data is under CC BY 4.0, and the values are statistics of a grid cell.

<details>
<summary>Licence, and what is not here</summary>

#### Licence

The data is the DWD's, and the licence is **CC BY 4.0** with the credit line "Source: Deutscher Wetterdienst", as for
every dataset of the DWD: the `metadata` block of an answer carries both (`provider.license`, `provider.attribution`;
the headers `X-Wetterdienst-License` and `X-Wetterdienst-Attribution` of a CSV answer). DWD's own description of
KOSTRA-DWD-2020 names the GeoNutzV (free reuse with a source note, "Open Data"); that of KOSTRA-DWD-2010R refers to the
terms of use of its Climate Data Center, which are those of every other dataset there. The `provider.copyright` names
the version (`© Deutscher Wetterdienst (DWD), KOSTRA-DWD-2010R`). The block says what was done in the
`processing_note` too: the values are DWD's statistics of the grid cell of the point, **not measurements at the
point**, selected for the cell, and no value is changed. The note does not use the sentence of
`interpolate` and `summarize` (selected or calculated from the provider's readings), because the values are not
readings and nothing is calculated from them. DWD offers tables for a site, for a fee, by e-mail to hydromet@dwd.de.

#### What is not here

- The GIS files (`gis/`), the `_KOG` files of 2010R, the parameters of the extreme-value distribution
  (`Parameter_KOSTRA-DWD-2020`) and the list of rain gauges the statistics are made from (`station_list_KOSTRA-DWD-2020.csv`).
- The uncertainty of 2010R, which DWD does not publish per cell, and an intensity of 2010R that is DWD's own: it is derived.
- Both versions at once: one request is one version.
- A lookup of a place by name, a range of points, or the statistics of a catchment.

</details>
