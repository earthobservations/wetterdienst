# Observation

Hourly, daily, monthly and annual values of the stations in Denmark, Greenland and the Faroe Islands.

```{provider-facts} dmi/observation
```

## A first request

The daily mean temperature of the first week of July 2024 in Copenhagen (station `06186`):

<!-- tabs -->

**Python**

```python
from wetterdienst.provider.dmi.observation import DmiObservationRequest

request = DmiObservationRequest(
    parameters=[
        "daily/data/temperature_air_mean_2m",
    ],
    start="2024-07-01",
    end="2024-07-07",
)
values = request.filter_by_station_id("06186").values().all()
print(values.df)
```

**Command line**

```bash
wetterdienst values \
  --provider=dmi \
  --network=observation \
  --parameters=daily/data/temperature_air_mean_2m \
  --stations=06186 \
  --timestamp=2024-07-01/2024-07-07
```

**REST**

```bash
curl -G "https://wetterdienst.eobs.org/api/v1/values" \
  -d "provider=dmi" \
  -d "network=observation" \
  -d "parameters=daily/data/temperature_air_mean_2m" \
  -d "stations=06186" \
  -d "timestamp=2024-07-01/2024-07-07"
```

**MCP**

The [MCP](../../../../usage/mcp.md) tool `values`:

```json
{
  "provider": "dmi",
  "network": "observation",
  "parameters": "daily/data/temperature_air_mean_2m",
  "stations": "06186",
  "timestamp": "2024-07-01/2024-07-07"
}
```

<!-- /tabs -->

## What to watch for

- **Days, months and years** are local civil periods, labelled by their date at UTC midnight.
- **The running month and year** are partial values marked `completeness:Incomplete`; the running day is left out ([more](#the-day-month-and-year-still-running-completeness)).
- **Quality:** `quality_flags` says whether DMI considers a value valid and from how many readings it is made.

## Datasets

```{provider-matrix} dmi/observation
```

<details>
<summary>Times, station identifiers, quality verdict and counts</summary>

#### Overview

DMI's open climate data service provides quality-controlled, aggregated station values for
stations in Denmark, Greenland and the Faroe Islands, at hourly, daily, monthly and annual
resolution. Data is served through DMI's key-less OGC API Features endpoint (`climateData`);
no authentication is required.

The provider queries the `climateData` `stationValue` collection, which returns every
available parameter for a station/resolution/date-range in a single request.

Hourly aggregates are aligned to UTC and labelled by the start of the hour (the 12 and 24 hour values and the readings at minute 0 by the end of it, see below). Daily, monthly
and annual aggregates use *local civil* period boundaries (e.g. a Danish day runs from local
midnight to local midnight); the provider labels each such aggregate by its civil calendar
date at UTC midnight. The requested date range is widened internally by a day on each side so
that this local/UTC offset never drops a boundary period from the result.

Each station's `country` is DMI's three-letter code for the country it is in: `DNK`, `GRL` or `FRO`.
DMI gives no region within a country, so `region` is null.

Each station's `wmo_id` is DMI's `wmoStationId` (`06180` for Copenhagen Airport), which DMI gives 901 of its
1,065 stations and always writes as the `station_id`. Only the numbers of the WMO blocks of Greenland (`04`),
Denmark and the Faroe Islands (`06`) are read: the 774 others (`05xxx`, `20xxx` to `34xxx`) are DMI's own numbers, mostly of its
automatic stations, which WMO's register (OSCAR) does not list, and would collide with real stations of other
countries. Their `wmo_id` is null. This is an exception to taking a documented field as published, made because
WMO's register shows the field is not WMO's for them: OSCAR lists 115 of the 127 numbers in the two blocks as
`0-20000-0-<number>` and none of the other 774.

A station's `wigos_id` is not in DMI's list. It is read from WMO's register OSCAR/Surface, which lists
`0-208-0-<stationId>` for the stations that it knows (`0-208-0-06126` is Aarslev, `stationId` `06126`, written with
its zero as in the register; read 2026-11-20, 116 of the 1,065 stations have one: 71 of Denmark, 6 of the Faroe Islands
and 39 of Greenland, such as `0-208-0-04202` for Pituffik, each within 10 km of the position OSCAR gives it). OSCAR
files Denmark and the Faroe Islands under `DNK` and Greenland under `GRL`, both with the issuer 208, so both registers
are read, and one that cannot be read is no register: the stations of the other have no `wigos_id` either.
The id is the exact one: the `station_id` is the local part of a WIGOS id of Denmark's issuer (`208`) with issue
number `0`, nothing is matched by name or position, and a station that has no such id has `wigos_id` null. A station
that OSCAR also lists as `0-20000-0-<WMO number>` has the national id here, as the column holds one. The register is
kept for a week in the cache and for a day in the process; where it cannot be read the stations still come back, with
`wigos_id` null and the warning `wigos-ids-unavailable` (see
[WIGOS ids of the stations](../../dwd/observation/index.md#wigos-ids-of-the-stations)).

Each value carries DMI's `qcStatus` in `quality_flags`, `manual` (quality controlled by DMI's
climatologists) or `none` (not controlled), followed by `validity:true` or `validity:false`. DMI
documents `validity` as whether the climatologists consider the value valid: "Invalid data is
generally not correct". It is `false` mostly for Greenland (station 04339 Ittoqqortoormiit has daily
precipitation totals of 1978 mm and annual ones of 9574 mm marked so) and rarely for Denmark. The
library returns those values, flags them `suspect:source` (the check `source`, soft by default, see
[below](#the-sources-own-verdict-source)) and leaves it to the caller to filter on the flag or to set the check `hard`, which
nulls them, with one more exception that is null whatever the mode of `source`: a value outside the generous physical range of its parameter, the check `range`, hard by default, which is
the one table of bounds of every provider (air temperature -90 to 60 °C; for precipitation 350 mm in an
hour, 1,850 mm in a day, 10,000 mm in a month and 30,000 mm in a year, the records of the WMO rounded outward (the month: Bureau of Meteorology), where DMI
validated 183.5, 641.8 and 3,291.3 mm at most; the largest amounts of a day or of half an hour, `precipitation_amount_max`
and `precipitation_amount_max_30min`, 1,850 and 350 mm) is null and
keeps what DMI wrote as the last token of `quality_flags`, `manual,validity:false,rejected:range,raw:17802` (the verdicts
of `range` and `source` on one value are one token, `rejected:range` alone, as the value is null). With
`plausibility={"range": "soft"}` the value is kept and flagged `manual,validity:false,suspect:range+source`
([plausibility checks](../../../plausibility.md)). So the
monthly 17,802 mm of 04339 for 2011-10 and its daily 1978 mm of 2011 are nulled. Its daily 989 mm of 2011, its monthly
3,229.9 mm of 2012-10, its yearly 9,574.3 mm (2014), 6,026.5 mm (2015) and 3,253.4 mm (2012, the
sum of that 3,229.9 mm and two months) are below the bounds and are not nulled by `range`: station 04390 has a year of
3,291.3 mm that DMI validated, so no range separates the two, and only `validity:false` tells, which the check `source`
reads: each is kept as `manual,validity:false,suspect:source`, and null as `rejected:source,raw:<text>` in `hard`. The
long shape drops the rows without a value by default, so the token shows with
`drop_nulls=False`.

DMI's `-0.1` in `precipitation_amount` and the largest amounts of a day or of half an hour is not an
amount but a code: "traces of precipitation, less than 0.1 kg/m2" ([DMI's climate data
documentation](https://www.dmi.dk/friedata/dokumentation/climate-data), "Precipitation Codes"). It is
read as `0.0` and keeps the text as the last token of `quality_flags`, `manual,validity:true,raw:-0.1`,
as the trace of KNMI, AEMET and Meteo-France's synop does.

DMI sums that code as `-0.1`: its monthly and annual `precipitation_amount` is the sum of the daily values with each
trace counted as `-0.1`, so such a total is 0.1 mm lower for every trace day in it. Station 22375, the one station
found with the code, has nine trace days in 2001 (checked on 2026-10-30 against the daily values of all stations for
1998 to 2004 and for January and July of the odd years from 1991 to 2025). Its June has three and a total of 44.7 mm,
which is the sum of the days with the traces as `-0.1`, against 45.0 mm with them as `0.0`. The other four months and
the year agree the same way: July 42.0 mm (42.1 with the trace as `0.0`), August 74.1 (74.2), September 139.6 (139.9),
October 43.5 (43.6) and the year 657.6 (658.5). The library returns the totals as DMI publishes them and
the daily trace as `0.0`, so the sum of the daily values it returns is 0.1 mm above DMI's total for each trace day
in it.

The heating degree days are two fields at DMI, by country, and one parameter here, `heating_degree_day`:
`acc_heating_degree_days_17` (17 °C minus the daily mean temperature; "graddage - Danmark") at the stations of
Denmark and `acc_heating_degree_days_19` (19 °C; "graddage - Grønland") at those of Greenland. No station has both
(checked on 2026-10-31 for all stations in the days of 2024-01-10 to 2024-01-12 and the months and years of 2022 and
2023), so the base of a value is that of the country of its station and the two are not comparable.

The summer days (`no_summer_days`) and tropical nights (`no_tropical_nights`) are counted by DMI "more than" 25 °C of
the highest and 20 °C of the lowest temperature of the day, where `count_days_summer` and `count_days_tropical_night`
count from the threshold. DMI's monthly counts are those of its daily values above the threshold in all 157 months
it published for 2010 to 2023 (of 168) at each of 06180, 06070 and 06041, and differ from the days at or above it in
5, 13 and 1 of them for the summer days and in 0, 1 and 1 for the tropical nights (a day at exactly 25.0 or 20.0 °C is not counted). Both are
published for the stations of Denmark and, the summer days only, for those of Greenland.

The highest and lowest pressure of a day (`pressure_air_sea_level_max` and `_min`) are the highest and lowest of the
hourly values of `mean_pressure`, which is reduced to mean sea level, and those of a month and a year the highest and
lowest of the daily values. DMI publishes them for 45 stations (38 in Greenland, 7 from 06007 to 06014), not at the hour
and not for the stations of Denmark proper.

The global radiation of a day, a month and a year (`mean_radiation`) is the energy summed over the span, which DMI
publishes in MJ/m² ("for all other time resolutions the unit is MJ/m^2"; the sum of the underlying hourly values times
3600 / 10^6). The library returns it as `radiation_global` in the unit asked for (MJ/m² by default, DMI's own
number). A clear June day in Denmark brings 15 to 30 MJ/m² (25.4 MJ/m² at 06041 on 2023-06-22, which the 24 hourly
means of that day add up to). The hour stays `radiation_global_intensity_mean`
in W/m². A day above 60 MJ/m², a month above 1,860 and a year above 22,000 are read as null: 04339 has days of 135 to 284
MJ/m² in the polar night of January 2021 that DMI marks valid.

The counts of days are `count_days_*` with the threshold of DMI's own definition (its calculation table, read on
2026-10-31), each held to the daily records DMI publishes. The cold days are those with a minimum temperature "less
than -10 °C" (`count_days_temperature_air_min_2m_lt_minus_10c`). The windy, stormy, storm and hurricane days
(`no_windy_days`, `no_stormy_days`, `no_days_w_storm`, `no_days_w_hurricane`) are the days on which the highest
10-minute mean wind speed (`max_wind_speed_10min`) was "greater or equal to" 10.8, 20.8, 24.5 and 28.5 m/s
(`count_days_wind_speed_rolling_mean_max_ge_10_8mps` and so on); the parameter list of the documentation says "mean
wind speed", but the counts fit the 10-minute maximum (the daily mean wind speed in 2 of 60 months at 06180, the
maximum in 59, and `>` in 27). The clear and cloudy days are those with a mean cloud cover "less than 20%" and
"greater than 80%" (`count_days_cloud_cover_total_mean_lt_20pct` and `_gt_80pct`), a day of exactly 20 % being no
clear day and one of exactly 80 % no cloudy day; DMI publishes them for every day as 1 or 0. The days with snow cover
are those with a snow depth "greater than 0" and a snow cover "greater than 50" percent
(`count_days_snow_cover_gt_50pct`, published for 2011 to 2015 only).

DMI also publishes the mean vapour pressure from the day on (`pressure_vapor_mean`), the greatest snow depth of a
month and a year (`snow_depth_max`; a 999.0 of September 2020 at 24043 and 31259 is no depth and is null), the highest
and lowest temperature and the precipitation of the last 12 and 24 hours (`temperature_air_max_2m_last_12h`,
`temperature_air_min_2m_last_12h`, `precipitation_amount_last_12h` and `_24h`) and the soil temperature at 10 cm
(`temperature_soil_mean_0_1m`). The 12 hour values are reports of 06:00 and 18:00 UTC (the temperatures also of 12:00
and 00:00 UTC for a few stations), the 24 hour values of 00:00, 06:00, 12:00 and 18:00 UTC, and they are stamped at
the end of their window, the report time: DMI's `from` is the start of the last hour of the window (17:00 for the
18:00 report), where the other values of the hour are stamped by their `from`, the readings at minute 0 apart.

Five more parameters are served (read on 2026-11-01). `temp_grass`
(`temperature_air_mean_grass_height`) is the air temperature at grass height, "5-20 cm over terrain", `temp_soil_30`
(`temperature_soil_mean_0_3m`) the soil temperature at 30 cm, `leaf_moisture` (`leaf_wetness_duration`; "leave
moisture", in Danish bladfugt) the minutes with a wet leaf and `vapour_pressure_deficit_mean`
(`vapor_pressure_deficit_mean`, in kPa; it comes back in hPa by default) the vapour pressure deficit, calculated from
the hourly mean temperature and mean relative humidity. DMI publishes these four by the hour and the day and not by the
month or the year. The hourly `temp_soil_30` is not served: DMI names no source for it ("N/A" in its calculation
table; the 10 cm value is documented as the mean of the hour) and states the mean only for the day, "the average of all
hourly values within a day", so the hour waits for DMI's answer. DMI customer service said on 2026-11-12 that it had forwarded the question and has
not answered it (2026-11-22). Only the daily mean is served; the hourly value can be added later without changing
anything served now.

The mean wind direction at minute 0 is `mean_wind_dir_min0` (`wind_direction_mean_last_10min`, hourly only, 47
stations: 40 of Greenland and 7 of the Faroe Islands in the station list of 2026-11-02), beside `mean_wind_dir`, the
mean of the hour. DMI's record of `from` 00:00 and `to` 01:00 holds the 10 minute value of 01:00 UTC (at 04220 on
2025-11-21 the records of 00:00, 03:00, 04:00 and 05:00 hold 208, 133, 181 and 171, the 10-minute `wind_dir` of metObs
at 01:00, 04:00, 05:00 and 06:00 UTC), so it is the mean of the 10 minutes before the end of the hour and is stamped
by `to`, like the 12 and 24 hour values. DMI codes a calm wind as 0 and writes north as 360 and sometimes as 0, and the
climate data gives no wind speed for that minute, so a 0 means "calm or north". It is returned as DMI writes it and
not nulled: the rule that nulls the 0 of `mean_wind_dir` needs the mean wind speed of the same record, which is
no speed at that minute. At 04220 (Aasiaat), 56 of the 1000 records of 2025-11-20 to 2026-01-01 are 0; the mean wind
speed of the record is 0 in 35 of them and above 0 (up to 2.0 m/s) in 21.

The hourly cloud cover (`mean_cloud_cover`, `cloud_cover_total`, the metObs `cloud_cover` "at minute 0", given by
part of the stations) is stamped by `to` as well: the record of `from` 11:00 and `to` 12:00 at 04250 on 2024-06-03 holds
10, the metObs reading of 12:00 UTC (the reading of 11:00 is 60). Against metObs at 18 Greenland stations (up to
30 days each of March, July and November 2025), the value of a record is the reading at its `to` in 10,287 of the 10,559 hours in which
the readings at `from` and `to` differ, and the reading at its `from` in 135. Before this stamp the hourly cloud cover
was dated an hour too early.

The hourly pressure (`mean_pressure`, `pressure_air_sea_level_mean`) is of two kinds, and the station's country in
the station list decides. In Denmark (`DNK`) it is "the average of the 6 underlying values within the hour": at 4 days
of November 2025 it equals the mean of the 10-minute `pressure_at_sea` of metObs stamped H+10 to H+60 in 97 of 97 hours
at most of the 60 stations with an hourly pressure (82 to 97 at most of the others; at 06070 and 06193 the
climate pressure is a steady offset from metObs's `pressure_at_sea` and matches in no or few hours), so the start of the record, `from`, is the
start of the hour it is the mean of, and it is stamped by `from`. In Greenland (`GRL`) and the Faroe Islands (`FRO`) it
is "pressure_at_sea at minute 0", the reading at the end of the record, and is stamped by `to`, like the wind direction
and the cloud cover at minute 0: against metObs at 39 stations of both (8 days each of July and November 2025), the
value is the reading at the `to` of the record in 13,862 of 13,862 hours (in 1,206 of them the reading at `from` is
the same); 06009 (4 days of November 2025) has 96 of 96 at `to`. At 04250 (Nuuk) on 2025-11-01 the records of `from` 01:00, 02:00 and
03:00 hold 1004.9, 1004.5 and 1004.0, the metObs readings of 02:00, 03:00 and 04:00 UTC (the readings of 01:00, 02:00
and 03:00 are 1005.2, 1004.9 and 1004.5). Before this stamp the pressure of Greenland and the Faroe Islands was dated
an hour too early; the name `pressure_air_sea_level_mean` is the same for all three, though it is a reading there.

In Greenland the hourly `mean_temp`, `mean_relative_hum`, `mean_wind_dir` and `max_wind_speed_3sec` are, by DMI's
calculation table, the value of the past hour or alternatively the one at minute 0 (`temp_mean_past1h` or `temp_dry`
at minute 0, `humidity_past1h` or `humidity`, `wind_dir_past1h` or `wind_dir`, `wind_gust_always_past1h`, the highest
gust of the hour, or `wind_max` at minute 0). Which of the two a record holds depends on the station and at some stations on the hour, and the record
carries nothing that tells them apart (`qcStatus`, `validity` and the times are the same kinds). Against metObs, in
8 days each of July and November 2025 the temperature of 16 stations (among them 04203, 04208, 04214, 04228 and 04312) is the
`temp_dry` of the `to` of the record in all of 386 hours, that of 20 stations (among them 04205, 04211 and 04250)
the `temp_mean_past1h` stamped `to`, and at 04221 261 of 386 hours are the mean and 155 the reading. The
humidity, the wind direction and the gust split the same way, by other sets of stations. They are served as DMI gives
them and stamped by `from`, so a reading at minute 0 lies an hour after its stamp (a value of the hour does not): a
value may lie up to one hour from its stamp, and the library does not tell the two apart (this would need a second
request to metObs for each station).

DMI says of `temp_grass`, `temp_soil_30`, `leaf_moisture` and `vapour_pressure_deficit_mean` (and of `temp_soil_10`) that they "are additional parameters, which are not quality controlled
by DMI's climatologists. As a result, data can be erronous", and their records carry `qcStatus` `none`. DMI customer
service said the same of `temp_grass`, `leaf_moisture` and `vapour_pressure_deficit_mean` on 2026-11-12. The library
marks no value for that, as `qcStatus` is no verdict (see
[the check `source`](../../../plausibility.md#the-sources-own-verdict-source)). The library holds the five new
parameters to the table of ranges like any other quantity (snow cover 0 to 100 %, leaf wetness the span and 5 % more,
the deficit -10 to 200 hPa, the temperatures those of their families), so what lies outside is null with
`rejected:range` and the number kept as `raw:`; values that cannot be real and lie inside are among what it returns.
The examples are not a list. Leaf wetness: the daily `leaf_moisture` is a sum although DMI's calculation table says
"average of all hourly values within a day", as 1332.0 at 06135 on 2025-06-10 and 364.0 on the 12th, which no mean of
minutes could be, and 1440.0 at 06068 on a day of 24 hours of 60.0, show, so it is the minutes of the day, 0 to 1440;
DMI customer service confirms it (2026-11-12): the sum of the hourly values, computed only when at least 22 hourly
values exist; some days are outside it (1442.0 at 06019 on 2022-05-24, which stays: it is within the span and 5 % more; negative
days down to -799.0 at 06041 on 2023-03-05 and at three more stations in the first quarter of 2023, which are null)
and so are some hours (62.0 at 06019 on 2022-05-24, which stays; -33.0 at 06041 on 2023-03-05, which is null). Grass
temperature: -48.0 °C by the hour at 06056 in July 2022 and 50.9 °C by the day at 06065 in 2013, both inside the range
and returned. Vapour pressure deficit, written to one decimal: some hours and days are slightly negative and marked
`validity:true` (-0.3 kPa at 06193 on 2025-07-25, -0.1 at 06169 on 2024-12-26), which the bound of -10 hPa leaves.

The snow cover (`snow_cover`) is the share of the ground covered by snow, observed by hand once a day like the snow
depth, so a day is 06:00 to 06:00 UTC and is labelled by the date it begins. DMI writes whole percent, "derived
directly, but codes are changed to %": all 62,399 values of 91 stations from 2011-01-01 to 2015-11-21 are 0 to 100, with
0, 25, 50, 75 and 100 the commonest (1,382 of 25 %, 997 of 50 %, 1,231 of 75 %, 4,696 of 100 %), and a 99 is a value
and no code, as 98 is. The climate data holds no snow cover from 2015-11-22 on and none by the month or the year, and
the hours of 15 January of each year from 2005 to 2026 hold none.

DMI customer service says (2026-11-12) that the snow cover is still observed, daily only, by 91 snow observers in the
season of 1 October to 30 April. Read live and key-less on 2026-11-12, the climate data (`stationValue`, `day`) has no
`snow_cover` after 2015-11-21 at any station: of the 91 stations, 74 have their last day on 2015-11-21 and the others
end earlier (the last of them 2015-11-20), and a request for `snow_cover` between 2015-11-22 and 2026-11-12 answers no
record, the seasons 2024/25 and 2025/26 and October and November 2026 included; the stop is in season, and the sampled
windows of January to April of 2016, 2017, 2019 and 2022 are empty as well. The `snow_depth` of the same collection goes
on (84 stations in the season 2025/26, 80 from 1 October 2026, the last day 2026-11-11). The observations are
published as the metObs parameter `snow_cover_man`, which DMI's calculation table names as the source of `snow_cover`
("derived directly ... but codes are changed to %"): 83 stations on 2025-10-01, 86 in January 2025, 82 in January
2026 and 80 from 1 October to 12 November 2026, observed from the end of September to the beginning of May (82 stations
on 2026-04-30 and 2026-05-03), with the codes 0 to 4 (not percent: 4 at 20000 on 2026-01-07 to 2026-01-11) and 0 only
in October and November 2026. 21 of those stations, such as 20119, 20315 and 31509, are none of the 91 of the
climate data. The library reads the climate data only, so it serves no snow cover after 2015-11-21.

DMI customer service answered the follow-up on 2026-11-19. `snow_cover_man` is reported once a day in the snow season
by manual observers: 0 means less than a quarter of the ground is covered, 1 about a quarter, 2 about half, 3 about
three quarters and 4 all of it. metObs is raw data and is not checked at all; the climate data is checked by DMI's
climatologists, which is why the two offer different parameters. DMI says that `snow_cover` of the climate data may have
stopped in 2015 because it is no longer quality checked, and has forwarded the question to its climatologists, who have
not answered (2026-11-22). wetterdienst does not read `snow_cover_man` (maintainer
decision of 2026-11-12 and 2026-11-19), so the snow cover stays as the climate data has it, ending on 2015-11-21. An
answer that changes this is a new issue ([GH-3762](https://github.com/earthobservations/wetterdienst/issues/3762)).

The mean vapour pressure (`pressure_vapor_mean`) is not checked itself: DMI computes it from the checked mean
temperature and mean relative humidity (DMI customer service, 2026-11-12), and its records still carry `qcStatus`
`manual`, which here refers to those two inputs. For Greenland and the Faroe Islands the daily, monthly and yearly
values (and the hourly ones they are computed from) are computed from however many values exist, even from a single one, and DMI
publishes the number of values behind each in the field `noValuesInCalculation` of the record. The library serves it as the
token `n:<count>` of `quality_flags` and judges a value of too few of them as the check `source` (see
[the count behind a value](#the-count-behind-a-value-n)). At 04219 (Qeqertarsuaq Heliport), whose count has fallen and which is inactive for parts of the year, the
five daily records between 2026-01-08 and 2026-01-15 hold 0.0 hPa from 1 or 2 values (with `validity:false`), the one of 2026-03-03
16.8 from 2 values and the one of 2026-04-20 0.0 from 7, so a value that cannot be real can stand on one reading (`manual,validity:true,n:2,suspect:source` for the 16.8).

#### Parameters DMI lists that are not served

DMI's station list names four parameters that the library does not serve (maintainer decisions of 2026-11-08 and
2026-11-12, GH-3762). DMI customer service says (2026-11-12) that all four are climate normals of 1961 to 1990 for
Greenland only, and that `no_days_fog` is no longer calculated because visibility is no longer quality checked:

- `no_days_fog` ("No. of days with fog (vis. < 1 km)"), `no_days_thunder` and `no_days_snowfall` are held only as
  climate normals: 130, 130 and 117 records of `timeResolution` `30years`, 1961-1990, for 10, 10 and 9 stations, all
  in Greenland. The service holds no value of any of them at `hour`, `day`, `month` or `year` (read live and key-less
  on 2026-11-08). The library has no 30-year-normal resolution, and a normal is no time series, so they are not
  served.
- `mean_absolute_humidity` states no statistic and no interval (a mean, a reading at minute 0, over an hour or a day),
  so the library cannot say what a value is and does not serve it. DMI holds it only as 13 records of
  `30years` (1961-1990) for one station, none at `hour`, `day`, `month` or `year` (same day).

#### The source's own verdict (`source`)

The check `source` reads `validity`, the token `validity:false` of `quality_flags`. DMI's [climate data API
documentation](https://www.dmi.dk/friedata/dokumentation/apis/climate-data-api-1) words the property of a `stationValue` as
"properties.validity: Boolean. Whether or not the value is considered valid by the climatologists. Invalid data is
generally not correct", and its [climate data page](https://www.dmi.dk/friedata/dokumentation/climate-data) says of
Greenland and the Faroe Islands: "Identified erroneous data will be labeled as excluded (see validity property)". The
`qcStatus` (`manual` or `none`) says whether a climatologist controlled the value and is no verdict, so it is not read.
DMI returns `validity:false` for a value of any resolution (read 2026-11-02: the daily `mean_wind_dir` of the day in
progress at the Faroe and Greenland stations 06014, 06009, 04390, 04208 and 04203, with `qcStatus` `none`), so a
`suspect:source` is no sign of a gross error: it is DMI's own flag, and the daily wind speeds of 30 to 76 m/s and gusts of 60 to
114 m/s of 06013 and 04341 that the library has met all carry it.

With `plausibility={"source": "hard"}` the value is null and the token is `rejected:source,raw:<text>`; the
default is `soft`, which keeps the value and writes `suspect:source`, so interpolation and summaries leave it
out. See [the check `source`](../../../plausibility.md#the-sources-own-verdict-source).

#### The count behind a value (`n`)

Every record of the `stationValue` answer carries `noValuesInCalculation`, the number of values the daily, monthly or
yearly value was computed from (hourly values for a day, daily values for a month or a year, as DMI's calculation
table says; the daily values of Greenland before its stations were automated are computed from the 8 three-hourly
synoptic readings of the day, `n:8`, and DMI marks them valid). The library writes it as the token `n:<count>` after `validity` (`manual,validity:true,n:2`), at every
resolution. DMI's [climate data page](https://www.dmi.dk/friedata/dokumentation/climate-data) says that "derived
values contain information on the amount of data behind the calculations", names no minimum count but that of the daily
cloud cover ("provided that there has to be at least 12 hourly values and there are not more than 2 hourly values
missing in a row"), and DMI customer service said (2026-11-12) that the values of Greenland and the Faroe Islands are
computed from however many values exist, even one.

The check `source` therefore judges a value computed from **fewer than half the readings its period has at least**, the
library's own rule, which DMI does not state: a daily value from fewer than **4** readings, a monthly value from fewer
than **14** daily values and a yearly value from fewer than **183**. A day has 24 hourly values in modern data, but the
daily values of Greenland before the automation are the mean, extreme or sum of the 8 three-hourly synoptic readings
(`n:8` for the temperature, pressure, humidity, wind, vapour pressure and cloud cover of 04360 Tasiilaq on
1975-06-01/02, 1995-06-01/02 and 2005-06-01/02, all `validity:true`), so half of 8 is the threshold, and it still
catches the days of 04219 from 1 or 2 readings. The 14 of 28 days and the 183 of 365 days are half of the shortest month
and year. A value soft-flagged `suspect:source` is a row without a value in `interpolate`, `summarize`, as every `suspect:` value is.
The value is kept as `suspect:source` (`manual,validity:true,n:2,suspect:source`, the 16.8 hPa of 04219 on 2026-03-03)
and null as `rejected:source,raw:<text>` with `plausibility={"source": "hard"}`, the same switch as `validity:false`.

The rule covers the averages, extremes and sums of the hourly values of a day and of the daily values of a month and a
year. It leaves out the parameters whose count is not the hours of the day or the days of the period: the daily
precipitation (some Greenland stations measure it by hand), snow depth, snow cover, the largest 30 minute
precipitation, the clear and cloudy days, the heating degree days of a day and the leaf wetness (which DMI computes
only from 22 hourly values itself), and every count of days and the greatest snow depth of a month and a year. The
hourly values carry the token and are not judged by it. A monthly or yearly value of a period that has not ended is
not judged either: its count is the readings so far, fewer than the period needs by construction, and the token
`completeness:Incomplete` says so (below). A day that has not ended is not returned at all.

#### The day, month and year still running (`completeness`)

DMI serves the daily, the monthly and the annual value of the day, month or year that is still running as the value of
that period, from the readings it has so far, and nothing in the record says so: it has `validity:true` and a
`qcStatus` of `none` (not controlled yet), which says that the value is not controlled and not that its period is
running. Read key-less on 2026-11-15: the daily `mean_temp` of 06180 for the day in progress from 16 readings (at 15:17
UTC), the annual one for 2026 from 319 days and the one of November from 15. Such a value is partial and changes with
every reading that comes in: the mean of the year so far where a caller expects the mean of the year.

A period has ended when the `to` of its record, which carries the offset of the place (`2026-12-01T00:00:00+01:00` for
the month of November at the Danish 06180, `2026-12-01T06:00:00+00:00` at the Greenland 04220: DMI counts the days of
Greenland from 06:00 UTC), is not after the time of the request, in UTC. At that instant the period has ended, a
microsecond before it has not. The time is the one the answer was asked for, or the one its cached copy was made at if
that was before: the answer is kept for five minutes. The rule is that of [`metno/frost`](../../metno/frost/index.md),
and the maintainer decided it for DMI on 2026-11-15 (GH-4087):

- A **daily** value of a day that has not ended is **left out**, with a `window-not-closed` warning that says how many
  values were left out at which stations and when the earliest day ends. It is not missing at the source: ask again
  once the day has ended.
- A **monthly** or **annual** value of a period that has not ended is **returned**, marked `completeness:Incomplete` in
  `quality_flags` after the count and before `raw` (`none,validity:true,n:319,completeness:Incomplete`), with the same
  warning. The mark is the one `metno/frost` writes and the Environment Agency's readings use. DMI writes only
  `Incomplete`, never `Complete`, so a period that has ended has no token, which is no claim that it is final. To keep
  the ended periods only, drop the rows whose `quality_flags` contain `completeness:Incomplete`, or end the window
  before the current month or year.
- `interpolate` and `summarize` cannot carry the mark, so they leave the monthly and annual value out too and tell
  them, with the daily ones, as a cause of `source-data-left-out`.
- An **hourly** value is not judged: DMI publishes an hour when it is over (read 2026-11-15 at 16:18 UTC: the latest
  `to` of the 72 hourly records of 06180 was 16:00).
- A value of a period that has not ended is not judged by its count (`n`, above): the count of a running period is the
  readings so far. A day, month or year that has ended is.

</details>

## License

Data is © DMI (Danish Meteorological Institute) and licensed under
[Creative Commons Attribution 4.0 International (CC BY 4.0)](https://creativecommons.org/licenses/by/4.0/), as
DMI's [terms of use](https://www.dmi.dk/friedata/dokumentation/terms-of-use) state.
See [DMI Open Data](https://www.dmi.dk/friedata/dokumentation/basics) for further information and usage
conditions.

```{toctree}
:hidden:

hourly.md
daily.md
monthly.md
annual.md
```
