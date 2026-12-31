# Read an estimate

Which stations each value was made from, why a value can be missing, and how to ask on the command line and over the
REST API.

## Stations of each row

A row names the stations its value was made from at that timestamp: those that had a reading there and went into it. In an
interpolation, a row made from one station is a nearby station that answered alone; a summary row always names one.
A row with no value names none.

The stations of the answer are listed once per dataset, with `distance` (km) from the point and
`elevation_difference` (m, the height of the point less the station's own, null where either is unknown):

| Where | How to get the list |
| --- | --- |
| Python | `result.stations.df` |
| Command line | `--with-stations` |
| REST API and MCP | `with_stations=true`; GeoJSON and compact text always have them |

A station is listed under each dataset of the request, so a station that gave only one of them can appear under
both. A result cut down afterwards (`filtered_by_date`, `filtered_by_sql`, `--sql-values`) lists the stations of the
rows that are left.

A CSV or other file of the rows holds the ids of a row joined by commas, not the list. Write the stations on their own
with `result.stations.to_csv()` or `.to_target(...)`.

## Empty or null

- **The parameter is not one the estimate covers**, see [what is left out](method.md#what-is-left-out). The answer has
  no rows for it, and one `parameter-not-estimated` warning names every such parameter. An interpolation names
  `summarize` for those that it covers.
- **No station with a record in the window is within the radius.** The answer has no rows, and a
  `no-station-within-distance` warning gives the radius, the option that set it and the nearest station.
  - A wider radius is not sure to give a value: the list does not say that station has this parameter.
  - Where no station of the list has a record in the window, the warning names none and says to ask for another window.
  - A station whose record ended before the window is not counted, except for ECCC, whose list cannot say.
- **The stations do not surround the point** (an interpolation only). The answer has a row per timestamp with a null
  value, and a `point-not-surrounded` warning says how many stations are listed within the radius and whether they, or
  those of them that gave a value, leave the point outside.
  - The listed stations are judged time by time, as their dates have them.
  - The warning is told where a parameter has no value at any timestamp and the stations with a value at some
    timestamp, taken together, do not surround the point (before 0.211.0 not where a station was left out for its
    height).
  - Where none of the stations read has a value, as with a station near the point that answers alone but has none, the
    listed ones not read are judged.
  - Where the listed stations do not surround the point, none is read.
  - For KNMI and AEMET only the 12 nearest listed stations are weighed: the warning says so where more are listed, and
    advises no wider distance where 12 are listed throughout.
- **Stations of unknown height were left out for an elevation, and the rest cannot answer.** An `elevation-unknown`
  warning names the parameters.
  - If nothing at all is answered and a parameter is left with no station, the request fails with
    `NoStationsWithElevationError` instead.
  - This holds for any number of stations in reach: an interpolation with one or two of them answers as one with three.
    Before 0.211.0 some of these cases gave an empty or null interpolation without an error or a warning.
- **Gaps (an interpolation).** A timestamp at which the stations with a reading do not surround the point is null. No
  warning is given where the stations with a value at some timestamp, taken together, surround the point, even if
  every timestamp is null.
- **A summary stopped early.** See [which stations are used](method.md#which-stations-are-used).
- **The stations in reach hold nothing for the window.** Neither of these warnings is given. A file or value that was
  let go is told as [left out](#what-the-source-left-out).

## What the source left out

A station read on the way can lose values: a file that could not be downloaded or read, a day the source has only
half of, a period that has not closed yet, or a value a hard [plausibility check](../../data/plausibility.md) rejects.

The estimate is made from the rest, and one `source-data-left-out` warning says how many stations were affected, why,
and the first ten. In Python, read warnings with `begin_response()` and `recorded_warnings()` from
`wetterdienst.util.response_warnings`, or in the log. What each code means is under [Warnings](../warnings.md).

A value a soft check flags is left out too, without a warning.

<details>
<summary>A station id that is not found</summary>

An id no station has is a `StationNotFoundError` (404 over REST). For `noaa/ghcn` daily, a station that exists but has
none of the requested parameters is a `StationLacksParametersError` (400): change the parameters, not the id. For
`dwd/observation`, `dwd/derived` and `hungaromet/observation`, where a directory of the provider's server came back
empty or without a description, an id that only it lists is a `StationListingIncompleteError` (502): try again later.

</details>

## What the answer says about itself

`metadata.request` has the `elevation` used (null for none) and `elevation_corrected`, the parameters brought to it.
A CSV over REST has the headers `X-Wetterdienst-Elevation` and `X-Wetterdienst-Elevation-Corrected`. The
`processing_note` says that the values were selected or calculated from the provider's readings, which a licence that
asks for changes to be indicated needs ([response metadata](../restapi/answers.md)).

## Command line

The options are on [Estimate a point on the command line](../cli/estimates.md). A rain example with a distance of its own:

```bash
wetterdienst interpolate \
  --provider=dwd \
  --network=observation \
  --parameters=hourly/precipitation/precipitation_amount \
  --latitude=52.8 \
  --longitude=12.9 \
  --timestamp=2022-01-01/2022-01-20 \
  --estimate-radius='{"precipitation_amount": 25}'
```

`summarize` takes the same options. It has no `--estimate-nearby-radius`: a summary takes the
nearest station anyway.

## REST API

The endpoints are [`/api/v1/interpolate`](../restapi/interpolate.md) and
[`/api/v1/summarize`](../restapi/summarize.md).

Both take the distances as query parameters, such as `estimate_radius_patchy`, the
same names on both. A parameter name that does not exist is a 400 and a negative distance a 422. The
resolution factors are not query parameters: a server scales by its own configuration.

The server bounds the work of a request: a distance is at most 200 km (`estimate_radius_patchy` is scaled by the
resolution on top), else a 422. The
stations within the widest radius are held to the server's [limit of stations](../restapi/limits.md), 100 by default,
else a 400. The library and the command line have none of these bounds.
