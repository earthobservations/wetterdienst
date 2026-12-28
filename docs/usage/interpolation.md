---
file_format: mystnb
kernelspec:
  name: python3
---

# Interpolation & Summary

Get a series for a point that has no station, from the stations around it. These are estimates: no instrument stands
at the point. For the weather at a town or a station, read a [station's values](python-api.md) instead. Both work with
the observation data of any provider.

## Which one to use

- **`interpolate`** blends the stations around the point, weighted by
  [natural neighbour](interpolation/method.md#which-stations-are-used). Use it for quantities that vary smoothly, such as
  temperature. It needs an extra: `pip install "wetterdienst[interpolation]"`.
- **`summarize`** takes, at each timestamp, the value of the nearest station that has one. Nothing is averaged, so
  it also answers for codes, counts and dates, and at the edge of a network. It needs no extra.

## Interpolate a point

The daily mean air temperature at 50.0° N, 8.9° E:

```{code-cell}
from wetterdienst.provider.dwd.observation import (
    DwdObservationRequest,
)

request = DwdObservationRequest(
    parameters=["daily/kl/temperature_air_mean_2m"],
    start="2022-01-01",
    end="2022-01-03",
)
result = request.interpolate(latlon=(50.0, 8.9))
result.df.select("timestamp", "value", "distance_mean")
```

`distance_mean` is in km. The column `taken_station_ids` names the stations of each value.

The same point in January 2022: the stations, their readings and the estimate. In the web app this is a live example of the
whole month; elsewhere it is the table of its first day.

<!-- live-estimate interpolation -->

Daily mean air temperature at 50.0° N, 8.9° E:

| Station | Distance | Height | 1 Jan 2022 | Weight |
| --- | --- | --- | --- | --- |
| Kahl/Main | 9.8 km | 108 m | 10.2 °C | 25 % |
| Schaafheim-Schlierbach | 10.2 km | 155 m | 10.2 °C | 39 % |
| Offenbach-Wetterpark | 12.9 km | 119 m | 9.9 °C | 28 % |
| Darmstadt | 20.7 km | 162 m | 8.9 °C | 8 % |
| **Estimate** | | | **10.0 °C** | |

Source: Deutscher Wetterdienst, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

<!-- /live-estimate -->

## Summarize around a point

The same request, without blending:

```{code-cell}
result = request.summarize(latlon=(50.0, 8.9))
result.df.select(
    "timestamp", "value", "distance", "taken_station_id"
)
```

`interpolate_by_station_id("02480")` and `summarize_by_station_id("02480")` take a station as the point, and fill
its gaps from the stations around it. The command line and the REST API do the same, see
[command line](cli/estimates.md) and [REST API](restapi/interpolate.md).

## The search radius

A station may be at most this far from the point:

| Quantity | Hourly | Other resolutions |
| --- | --- | --- |
| temperature, humidity, pressure, wind speed, radiation and others that vary slowly | 40 km | 40 km |
| precipitation, new snow, visibility and their codes and day counts | 20 km | 15 km for minutes, 30 km for 6 hours and subdaily, 40 km for daily and coarser |

Change it for a request, in km:

```python
from wetterdienst import Options

options = Options(
    estimate_radius_smooth=60.0,
    estimate_radius={"precipitation_amount": 25.0},
)
DwdObservationRequest(
    parameters=["hourly/precipitation/precipitation_amount"],
    start="2022-01-01",
    end="2022-01-20",
    options=options,
)
```

A wider radius answers more often, from stations that say less about the point. All radius options are on
[Settings and options](settings.md#options).

## Elevation

Stations at other heights say other things about the same weather. Give the point's height in metres, and air
temperature, dew point and station pressure are brought to it from each station's height:

```python
request.interpolate(latlon=(47.48, 11.06), elevation=1500)
```

`summarize` takes `elevation=` too. A station named as the point brings its own height. Without a height nothing is
corrected, and other quantities never are. A station whose height is unknown is left out for the corrected ones.
How it is done and how good it is for pressure: [Height and pressure](interpolation/method.md#height-and-pressure).

## Precipitation and zeros

Rain and new snow are often zero. A wet station beside a dry one would give a drizzle that fell nowhere. So an
interpolation answers **0** where the stations that recorded something carry too little of the weight:

| Values | The wet stations must carry at least |
| --- | --- |
| finer than daily (minutes, hourly, 6 hours, subdaily) | 30 % of the weight |
| daily, monthly, annual | 50 % of the weight |
| a total of 24 hours or several days in any dataset (`_last_24h`, `_multiday`) | 50 % of the weight |

A station within 1 km answers alone, as it is. A summary takes one station's reading, zeros included. Because the
shares differ, a 24-hour total can be 0 where a shorter total at the same time is not.

Rain over a short time is often local, so this matters most there. Measured with DWD stations all over Germany,
December 2025 to November 2026, each left out and estimated from the others:

- **Totals:** hourly values added up over a year came out 2.5 % lower than measured, 10-minute values 4 % lower.
- **Single values:** of the hours estimated as wet (0.1 mm or more), 17 % were dry. Ask a station's
  `values` where one hour matters.
- **Heavy rain:** the wettest 1 % of the hours came out about 25 % too low.
- Estimated hours added up can give a little less than the estimate from daily values.

How good are daily values? DWD stations were left out one at a time and estimated from the others (daily rain,
2018 to 2020, 88 stations around Berlin, in the Harz and around Garmisch):

- The mean error was 0.68 mm a day: 0.37 around Berlin, 0.65 in the Harz, 1.04 around Garmisch. Taking the nearest
  station instead gave 0.85 mm.
- It rained on 45.1 % of the days, measured 45.0 %. Without the rule it was 55.3 %.

The limits: amounts are not adjusted for hills and mountains, and a shower between the stations can be missed
altogether. More in [How an estimate is made](interpolation/method.md#rain-and-new-snow).

## Supported parameters

- **Interpolated and summarized:** temperature, pressure, humidity, wind speed, radiation, precipitation, snow depth,
  visibility.
- **Summarized only:** weather codes of precipitation and visibility, counts of days, dates of phenology and the
  highest UV index of the day.
- **Neither:** wind directions, quality marks and uncertainties, readings of one body of water or one road, cloud and
  ground layers, events a source notes only where they happened, pollen classes.

The [parameter glossary](../data/parameters.md) says it for every name. A parameter that is not estimated is left out
of the answer with a `parameter-not-estimated` warning. The
[full list](interpolation/method.md#what-is-left-out) is on the next page.

## Which stations an answer was made from

Every row names them, and the stations can differ from one timestamp to the next. An interpolation has
`taken_station_ids` and `distance_mean` (km), a summary `taken_station_id` and `distance` (km).
`result.stations.df` lists the stations with `distance` and `elevation_difference`. More on
[Read an estimate](interpolation/answers.md).

## When the answer is empty or null

- **No rows, `parameter-not-estimated`:** the parameter is not estimated. Try `summarize`, or `values` of a station.
- **No rows, `no-station-within-distance`:** no station is within the radius. The warning names the nearest one and
  the option to raise, or, if no station has a record in the window, says to ask for another window.
- **Null values, `point-not-surrounded`:** the stations in the radius do not surround the point, such as at a coast or
  the edge of a network. Raise the radius, or use `summarize`.
- **Missing or null with an elevation, `elevation-unknown`:** stations of unknown height were left out, and the rest
  cannot answer. If nothing is answered and a parameter has no station left, the request fails with
  `NoStationsWithElevationError`. Before 0.211.0 some of these cases gave an empty or null interpolation without an
  error or a warning.
- **Null at some or all timestamps, no warning:** the stations with a reading then do not surround the point.
- **Null values or no rows otherwise:** the stations hold nothing for the window.

The [details](interpolation/answers.md#empty-or-null) say more.

<details>
<summary>Where the old sections went</summary>

#### Interpolation

[Interpolate a point](#interpolate-a-point) and [How an estimate is made](interpolation/method.md).

#### Summary

[Summarize around a point](#summarize-around-a-point).

#### What the source left out

[What the source left out](interpolation/answers.md#what-the-source-left-out).

#### Pressure

[Height and pressure](interpolation/method.md#height-and-pressure).

#### The heterogeneous radius follows the resolution

[The radius and the resolution](interpolation/method.md#the-radius-and-the-resolution).

#### Other options

[Settings and options](settings.md#options).

#### Command line

[Command line](interpolation/answers.md#command-line).

#### REST API

[REST API](interpolation/answers.md#rest-api).

</details>

```{toctree}
:hidden:

How an estimate is made <interpolation/method.md>
Read an estimate <interpolation/answers.md>
```
