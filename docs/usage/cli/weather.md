# Warnings, storms and rain on the command line

DWD's weather warnings, thunderstorm cells and design rainfall, and the radar sites. These are Germany only, except
the radar list, which covers Europe. The formats and `--target` are on [Output and files](output.md).

## alerts

The warnings in force, one row each, with their areas. Without a place you get all warnings of Germany. An empty result
means no warning was active.

```bash
wetterdienst alerts --latitude=54.32 --longitude=10.14
```

The answer is [described on the alerts data page](../../data/provider/dwd/alerts/index.md).

<!-- options: alerts -->
<!-- parameters -->

- **`--granularity`** · one of `community`, `district` · default `community`

  Warnings per municipality (Gemeinde) or district (Landkreis).

- **`--language`** · one of `de`, `en`, `es`, `fr`, `mul` · default `en`

  The language of the texts. `mul` gives eight languages, seven of them under `translations`.

- **`--name`** · text · optional

  Only areas with this German name or warn cell id, such as `München`, not `Munich`. A point is more reliable.

<!-- /parameters -->
<!-- /options -->

<!-- options: alerts storm-cells -->
<!-- parameters -->

- **`--timestamp`** · text · optional

  A time (UTC if no offset) within about the last 48 hours. Default: the latest.

- **`--latitude`** · number, -90 to 90 · optional

  Only what covers this point. Give it with `--longitude`.

- **`--longitude`** · number, -180 to 180 · optional

  The longitude of the point.

<!-- /parameters -->
<!-- /options -->

A name matches as a word in every area that has it: `Hamburg` also finds `Wentorf bei Hamburg`. With both a name and a
point, both must hold. An edge counts as inside an area.

## storm-cells

The thunderstorm cells of the newest radar scan, with their forecast tracks. Often there are none, and the answer is empty.

```bash
wetterdienst storm-cells --latitude=52.52 --longitude=13.40 --distance=25 \
  --track=false
```

<!-- options: storm-cells -->
<!-- parameters -->

- **`--distance`** · number, 0 or more · optional

  With a point, also the cells whose outline comes within this many km of it.

- **`--left`**, **`--right`** · number, -180 to 180 · optional

  West and east longitude of a box. Give all four edges.

- **`--bottom`**, **`--top`** · number, -90 to 90 · optional

  South and north latitude of the box.

- **`--min-severity`** · whole number, 0 to 3 · optional

  This severity and above: 0 weak, 1 moderate, 2 severe, 3 extreme.

- **`--track`** · true or false · default `true`

  Each cell's forecast positions, 12 up to 60 minutes ahead.

- **`--geometry`** · one of `outline`, `centroid` · default `outline`

  The outline of a cell, or the point of its centre.

<!-- /parameters -->
<!-- /options -->

## kostra

Design rainfall (KOSTRA) of the grid cell at a point in Germany: for durations of 5 minutes to 7 days and return periods
of 1 to 100 years, the depth, the intensity and DWD's uncertainty.

The rain of one hour that is reached once in 100 years on average, at a point in Berlin:

```bash
wetterdienst kostra --latitude=52.52 --longitude=13.40 --duration=60 \
  --return-period=100 --format=csv
```

```text
duration_minutes,return_period_years,depth_mm,intensity_l_s_ha,uncertainty_percent
60,100,48.9,135.8,25.0
```

<!-- options: kostra -->
<!-- parameters -->

- **`--latitude`** · number, -90 to 90 · required

  The point. DWD's grid covers Germany and about 10 km around it.

- **`--longitude`** · number, -180 to 180 · required

  The longitude of the point.

- **`--duration`** · whole number · optional

  Only this duration in minutes, such as `60`. Default: all.

- **`--return-period`** · whole number · optional

  Only this period in years, such as `100`. Default: all nine.

- **`--version`** · one of `2020`, `2010R` · default `2020`

  The current KOSTRA-DWD (5 km cells) or the previous one.

<!-- /parameters -->
<!-- /options -->

<details>
<summary>Durations, versions and speed</summary>

- The durations are 5, 10, 15, 20, 30, 45, 60, 90, 120, 180, 240, 360, 540, 720, 1080, 1440, 2880, 4320, 5760, 7200,
  8640 and 10080 minutes. `2010R` stops at 4320.
- One duration reads one file of DWD. Without it all are read (22 for 2020), about 2 s the first time, then cached.
- `2010R` has cells of 8.15 by 8.20 km and DWD gives only the depth; the intensity is derived.
- A point outside Germany and its border, or in the sea, is refused.

</details>

## radar

The radar sites. It lists sites only, not images: see the [radar routes](../restapi/radar.md) for those.

```bash
wetterdienst radar --odim-code=deasb
```

Choose the sites with exactly one of the first five options:

<!-- options: radar -->
<!-- parameters -->

- **`--dwd`** · true or false · default `false`

  The sites DWD operates.

- **`--all`** · true or false · default `false`

  Every OPERA site in Europe.

- **`--odim-code`** · text · optional

  The site with this ODIM code.

- **`--wmo-code`** · whole number · optional

  The site with this WMO code.

- **`--country-name`** · text · optional

  The sites in this country.

- **`--indent`** · whole number · default `4`

  Indent of the JSON.

<!-- /parameters -->
<!-- /options -->

The sites come from EUMETNET OPERA; the positions of Flechtdorf and Eisberg are Deutscher Wetterdienst's. The credit line is printed on stderr.

## What can go wrong

| What you see | Why | Exit |
| --- | --- | --- |
| `--latitude and --longitude are given together` | only one was given | `2` |
| `kostra` refuses a point | outside Germany or in the sea | `2` |
| `radar` finds no site | no site has that code or country | `1` |
| a time refused | older than the about 48 hours DWD keeps | `2` |
