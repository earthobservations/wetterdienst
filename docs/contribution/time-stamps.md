# Timestamps in the providers' code

What the readers do around the stamps: which files a request's bounds select, how the window is cut, and what
earlier versions did. What a stamp means, with the evidence, is in
[Time zones and reference times](../data/time_reference.md). The type of the `timestamp` column of every values result
is checked in each provider test (`tests/provider/conftest.py`).

## aemet

- Afterwards src/wetterdienst/model/values.py keeps rows with start \<= timestamp \<= end (closed both), naive start/end tagged and aware ones converted to UTC at src/wetterdienst/model/request.py. (Rows: observation/hourly; observation/daily (data); observation/monthly.)
- Request bounds are converted to UTC (src/wetterdienst/model/request.py) and sent as '%Y-%m-%dT%H:%M:%SUTC' in 179-day chunks (api.py). (Rows: observation/daily (data).)
- Request handling as for prec (api.py). (Rows: observation/daily (data).)
- Years requested come from the UTC-converted bounds (request.py; api.py, 3-year chunks). (Rows: observation/monthly.)
- Years from the UTC-converted bounds (request.py; api.py). (Rows: observation/annual.)
- Afterwards src/wetterdienst/model/values.py keeps rows with start \<= timestamp \<= end (closed both), naive start/end tagged and aware ones converted to UTC at src/wetterdienst/model/request.py (so start=2024-06-01 drops the 2024 annual row). (Rows: observation/annual.)

## chmi

- Request bounds: naive -\> UTC (model/request.py). (Rows: all of them.)
- Output cut inclusively to \[start, end\] (model/values.py). (Rows: all of them.)

## dmi

- Request bounds astimezone(UTC). (Rows: observation/hourly (data).)
- Framework trims inclusively. (Rows: observation/hourly (data).)
- +-1 day query margin, framework trims. (Rows: observation/monthly (data); observation/annual (data).)

## dwd

- Request side: naive start/end are taken as UTC (src/wetterdienst/model/request.py), the window filter is inclusive at both ends (src/wetterdienst/model/values.py). (Rows: observation/1_minute; observation/5_minutes; observation/10_minutes (temperature_air); observation/10_minutes (precipitation, solar, wind, wind_extreme, temperature_extreme); observation/10_minutes (urban_temperature_air); observation/10_minutes (urban_temperature_extreme, urban_wind_extreme, urban_precipitation, urban_pressure, urban_temperature_soil, urban_solar, urban_wind); observation/hourly (temperature_air); observation/hourly (precipitation); observation/hourly (solar); observation/hourly (wind); observation/hourly (dew_point, moisture, pressure); observation/hourly (wind_extreme); observation/hourly (wind_synoptic); observation/hourly (cloud_type, cloudiness, visibility, weather_phenomena); observation/hourly (sun); observation/hourly (temperature_soil); observation/hourly (urban_temperature_air); observation/hourly (urban_precipitation); observation/hourly (urban_pressure); observation/hourly (urban_temperature_soil); observation/hourly (urban_sun, urban_wind); observation/subdaily (temperature_air); observation/subdaily (cloudiness, moisture, pressure, soil, visibility, wind); observation/subdaily (wind_extreme); observation/daily (climate_summary); observation/daily (precipitation_more); observation/daily (solar); observation/daily (temperature_soil); observation/daily (water_equivalent); observation/daily (weather_phenomena, weather_phenomena_more); observation/monthly (climate_summary); observation/monthly (climate_indices, precipitation_indices, precipitation_more, weather_phenomena); observation/annual.)
- The period choice converts the interval to Europe/Berlin only to pick historical/recent/now files (src/wetterdienst/provider/dwd/observation/api.py). (Rows: observation/1_minute; observation/5_minutes; observation/10_minutes (temperature_air); observation/10_minutes (precipitation, solar, wind, wind_extreme, temperature_extreme); observation/10_minutes (urban_temperature_air); observation/10_minutes (urban_temperature_extreme, urban_wind_extreme, urban_precipitation, urban_pressure, urban_temperature_soil, urban_solar, urban_wind); observation/hourly (temperature_air); observation/hourly (precipitation); observation/hourly (solar); observation/hourly (wind); observation/hourly (dew_point, moisture, pressure); observation/hourly (wind_extreme); observation/hourly (wind_synoptic); observation/hourly (cloud_type, cloudiness, visibility, weather_phenomena); observation/hourly (sun); observation/hourly (temperature_soil); observation/hourly (urban_temperature_air); observation/hourly (urban_precipitation); observation/hourly (urban_pressure); observation/hourly (urban_temperature_soil); observation/hourly (urban_sun, urban_wind); observation/subdaily (temperature_air); observation/subdaily (cloudiness, moisture, pressure, soil, visibility, wind); observation/subdaily (wind_extreme); observation/daily (climate_summary); observation/daily (precipitation_more); observation/daily (solar); observation/daily (temperature_soil); observation/daily (water_equivalent); observation/daily (weather_phenomena, weather_phenomena_more); observation/monthly (climate_summary); observation/monthly (climate_indices, precipitation_indices, precipitation_more, weather_phenomena); observation/annual.)
- Request bounds: naive start/end taken as UTC, aware ones converted to UTC (model/request.py). (Rows: mosmix/hourly; dmo/hourly; swsmos/hourly; poi/hourly; phenology/annual.)
- Rows cut with is\_between(start, end, closed='both') (model/values.py). (Rows: mosmix/hourly; dmo/hourly; swsmos/hourly; poi/hourly; phenology/annual.)
- Period choice derives year boundaries in Europe/Berlin (api.py). (Rows: phenology/annual.)
- Request side: naive start/end taken as UTC (src/wetterdienst/model/request.py). (Rows: derived/hourly (radiation_global); derived/hourly (sunshine_duration); derived/daily (soil); derived/monthly (soil).)
- Window filter inclusive at both ends (src/wetterdienst/model/values.py). (Rows: derived/hourly (radiation_global); derived/hourly (sunshine_duration); derived/daily (soil); derived/monthly (soil).)
- Until GH-2679 the stamp kept the start's time of day and offset (a start of 06:30 gave 2025-01-01 06:30 UTC), and a start of 2025-01-01T00:00+01:00 fetched December to February for a January to March request and stamped them 2024-12-31 23:00, 2025-01-31 23:00 and 2025-02-28 23:00 UTC. (Rows: derived/monthly (heating_degreedays, cooling_degreehours_13, cooling_degreehours_16, cooling_degreehours_18).)
- Until GH-2679 the stamp and the file named by it followed the start's time of day and offset, as for heating\_degreedays. (Rows: derived/monthly (climate_correction_factor).)

## eccc

- It was once localised with the station's \*civil\* zone, which stamped every value 1 h early during DST (GH-2675). (Rows: observation/hourly.)
- it was localised as the station's civil midnight, Toronto 05:00 UTC in winter and 04:00 UTC in summer, until GH-2683. (Rows: observation/daily.)
- Request window applied afterwards, both ends inclusive, so start=end=D returns D. (Rows: observation/daily.)
- it was localised as the station's civil midnight, Toronto 05:00 UTC Nov-Mar and 04:00 UTC Apr-Oct, until GH-2683. (Rows: observation/monthly.)

## fmi

- Request bounds astimezone(UTC) and sent as …Z (api.py) in 168 h windows sharing boundaries, de-duplicated on (parameter, timestamp) (api.py). (Rows: observation/hourly (data).)
- Framework trims inclusively. (Rows: observation/hourly (data).)
- Framework trims inclusively, so a mid-day start excludes that day's 00:00 row. (Rows: observation/daily (data).)

## imgw

- File pruning widened by 2 months (api.py) and per-file ranges from the hydrological year (api.py). (Rows: hydrology/daily (hydrology).)
- Request bounds as above (inclusive). (Rows: hydrology/monthly (hydrology).)
- Request bounds: naive start/end taken as UTC (model/request.py), rows kept with is\_between(start, end, closed='both') (model/values.py). (Rows: meteorology/daily (synop); meteorology/daily (climate); meteorology/daily (precipitation).)
- File pruning by UTC month/year ranges (meteorology/api.py, fileindex.py). (Rows: meteorology/daily (synop); meteorology/daily (climate); meteorology/daily (precipitation).)
- Files pruned by year ranges (api.py). (Rows: meteorology/monthly (synop); meteorology/monthly (climate, precipitation).)
- Request bounds as for daily (request.py, values.py, inclusive). (Rows: meteorology/monthly (synop); meteorology/monthly (climate, precipitation).)

## ipma

- Afterwards src/wetterdienst/model/values.py keeps rows with start \<= timestamp \<= end (closed both), naive start/end tagged and aware ones converted to UTC at src/wetterdienst/model/request.py. (Rows: observation/hourly.)

## lhmt

- Framework trims inclusively. (Rows: observation/hourly (data).)

## noaa

- The request window is applied afterwards, both ends inclusive (model/values.py). (Rows: ghcn/hourly.)
- Until GH-2683 the station's base (standard, DST-free) UTC offset from tzfpy was subtracted, which stamped NYC 05:00 UTC and Tokyo 15:00 UTC the day before. (Rows: ghcn/daily.)
- Request bounds without zone are UTC, both ends inclusive (model/request.py, model/values.py), so start=end=D returns D. (Rows: ghcn/daily.)

## rmi

- Output cut inclusively (model/values.py). (Rows: all of them.)

## wsv

- The request window is applied afterwards, both ends inclusive. (Rows: all of them.)

## ea

- Request bounds sent as zone-less \`mineq-dateTime\`/\`maxeq-dateTime\` with a 1-day margin each side (api.py), window applied afterwards, both ends inclusive. (Rows: hydrology/15_minutes.)
- Until GH-2683 the stamps were kept as dated, 09:00 UTC for the mean. (Rows: hydrology/daily.)

## eaufrance

- The request window is applied afterwards, both ends inclusive. (Rows: all of them.)

## geosphere

- Request bounds converted to UTC, widened by 1 day each side and sent as UTC (api.py), then cut inclusively (model/values.py). (Rows: all of them.)

## meteofrance

- Request bounds: naive start/end -\> UTC (model/request.py), filter is\_between closed='both' (model/values.py). (Rows: observation/daily (core); observation/daily (others); observation/6_minutes (data); observation/hourly (core, others); observation/hourly (core); observation/hourly (others); observation/monthly (data).)
- Period buckets picked by calendar year of start/end (observation/api.py). (Rows: observation/daily (core); observation/daily (others); observation/monthly (data).)
- Period files picked by the year of start/end moved to FU, the year of their stamps (observation/api.py). (Rows: observation/6_minutes (data); observation/hourly (core, others); observation/hourly (core); observation/hourly (others).)

## meteoswiss

- Decade-chunked historical files (named by the decade of their UTC time stamps) chosen by comparing the decade with the UTC year of start/end (api.py). (Rows: observation/10_minutes; observation/hourly.)
- Until GH-2680 the year of a bound was read as written, so a request such as 2010-01-01T00:30:00+02:00 (2009-12-31 22:30 UTC) chose the 2010-2019 file and returned no rows. (Rows: observation/10_minutes; observation/hourly.)
- Output cut inclusively (model/values.py). (Rows: all of them.)
- The files of this resolution have no decade in their names, so the request bounds choose no file by year (api.py). (Rows: observation/daily; observation/monthly; observation/annual.)

## metno

- Request bounds are converted to UTC and written with strftime('%Y-%m-%dT%H:%M:%S') (api.py, \_frost\_time), which Frost reads as UTC. (Rows: all of them.)
- Until GH-2681 they were written as the wall clock of the zone they were held in, so a bound in another zone named an instant its offset away. (Rows: all of them.)

## smhi

- Both periods (corrected-archive, latest-months) are always fetched and de-duplicated on timestamp (api.py). (Rows: observation/1_minute (data); observation/hourly (data); observation/daily (data); observation/monthly (data).)
- Request bounds only via the framework's inclusive is\_between (model/values.py). (Rows: observation/1_minute (data); observation/hourly (data); observation/daily (data); observation/monthly (data).)
