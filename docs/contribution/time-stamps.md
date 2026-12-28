# Timestamps in the providers' code

What the readers do around the stamps: which files a request's bounds select, how the window is cut, and what
earlier versions did. What a stamp means, with the evidence, is in
[Time zones and reference times](../data/time_reference.md). The type of the `timestamp` column of every values result
is checked in each provider test (`tests/provider/conftest.py`).

## aemet

A file named without a path is in the directory of the row's network, `src/wetterdienst/provider/aemet/<network>/`; `request.py` and `values.py` are in `src/wetterdienst/model/`.

- After the download, src/wetterdienst/model/values.py keeps rows with start \<= timestamp \<= end (closed both), naive start/end tagged and aware ones converted to UTC at src/wetterdienst/model/request.py. (Rows: observation/hourly; observation/daily (data); observation/monthly.)
- Request bounds are converted to UTC (src/wetterdienst/model/request.py) and sent as '%Y-%m-%dT%H:%M:%SUTC' in 179-day chunks (api.py). (Rows: observation/daily (data).)
- For all parameters but `prec`, request handling as for `prec` (api.py). (Rows: observation/daily (data).)
- Years requested come from the UTC-converted bounds (request.py; api.py, 3-year chunks). (Rows: observation/monthly.)
- Years from the UTC-converted bounds (request.py; api.py). (Rows: observation/annual.)
- After the download, src/wetterdienst/model/values.py keeps rows with start \<= timestamp \<= end (closed both), naive start/end tagged and aware ones converted to UTC at src/wetterdienst/model/request.py (so start=2024-06-01 drops the 2024 annual row). (Rows: observation/annual.)

## chmi

A file named without a path is in the directory of the row's network, `src/wetterdienst/provider/chmi/<network>/`; `request.py` and `values.py` are in `src/wetterdienst/model/`.

- Request bounds: naive -\> UTC (model/request.py). (Rows: every observation row.)
- Output cut inclusively to \[start, end\] (model/values.py). (Rows: every observation row.)

## dmi

A file named without a path is in the directory of the row's network, `src/wetterdienst/provider/dmi/<network>/`; `request.py` and `values.py` are in `src/wetterdienst/model/`.

- Request bounds astimezone(UTC). (Rows: observation/hourly (data).)
- Framework trims inclusively. (Rows: observation/hourly (data).)
- +-1 day query margin, framework trims. (Rows: observation/monthly (data); observation/annual (data).)

## dwd

A file named without a path is in the directory of the row's network, `src/wetterdienst/provider/dwd/<network>/`; `request.py` and `values.py` are in `src/wetterdienst/model/`.

- Request side: naive start/end are taken as UTC (src/wetterdienst/model/request.py), the window filter is inclusive at both ends (src/wetterdienst/model/values.py). (Rows: every observation row.)
- The period choice converts the interval to Europe/Berlin only to pick historical/recent/now files (src/wetterdienst/provider/dwd/observation/api.py). (Rows: every observation row.)
- Request bounds: naive start/end taken as UTC, aware ones converted to UTC (model/request.py). (Rows: every mosmix row; every poi row; dmo/hourly; swsmos/hourly; phenology/annual.)
- Rows cut with is\_between(start, end, closed='both') (model/values.py). (Rows: every mosmix row; every poi row; dmo/hourly; swsmos/hourly; phenology/annual.)
- Period choice derives year boundaries in Europe/Berlin (api.py). (Rows: phenology/annual.)
- Request side: naive start/end taken as UTC (src/wetterdienst/model/request.py). (Rows: derived/hourly (radiation_global); derived/hourly (sunshine_duration); derived/daily (soil); derived/monthly (soil).)
- Window filter inclusive at both ends (src/wetterdienst/model/values.py). (Rows: derived/hourly (radiation_global); derived/hourly (sunshine_duration); derived/daily (soil); derived/monthly (soil).)
- Until GH-2679 the stamp kept the start's time of day and offset (a start of 06:30 gave 2025-01-01 06:30 UTC), and a start of 2025-01-01T00:00+01:00 fetched December to February for a January to March request and stamped them 2024-12-31 23:00, 2025-01-31 23:00 and 2025-02-28 23:00 UTC. (Rows: derived/monthly (heating_degreedays, cooling_degreehours_13, cooling_degreehours_16, cooling_degreehours_18).)
- Until GH-2679 the stamp and the file named by it followed the start's time of day and offset, as for heating\_degreedays. (Rows: derived/monthly (climate_correction_factor).)

## eccc

A file named without a path is in the directory of the row's network, `src/wetterdienst/provider/eccc/<network>/`; `request.py` and `values.py` are in `src/wetterdienst/model/`.

- The hourly stamp was once localised with the station's \*civil\* zone, which stamped every value 1 h early during DST (GH-2675). (Rows: observation/hourly.)
- `LOCAL_DATE` was localised as the station's civil midnight, Toronto 05:00 UTC in winter and 04:00 UTC in summer, until GH-2683. (Rows: observation/daily.)
- Request window applied afterwards, both ends inclusive, so start=end=D returns D. (Rows: observation/daily.)
- `LOCAL_DATE` was localised as the station's civil midnight, Toronto 05:00 UTC Nov-Mar and 04:00 UTC Apr-Oct, until GH-2683. (Rows: observation/monthly.)

## fmi

A file named without a path is in the directory of the row's network, `src/wetterdienst/provider/fmi/<network>/`; `request.py` and `values.py` are in `src/wetterdienst/model/`.

- Request bounds astimezone(UTC) and sent as …Z (api.py) in 168 h windows sharing boundaries, de-duplicated on (parameter, timestamp) (api.py). (Rows: observation/hourly (data).)
- Framework trims inclusively. (Rows: observation/hourly (data).)
- Framework trims inclusively, so a mid-day start excludes that day's 00:00 row. (Rows: observation/daily (data).)

## imgw

A file named without a path is in the directory of the row's network, `src/wetterdienst/provider/imgw/<network>/`; `request.py` and `values.py` are in `src/wetterdienst/model/`.

- File pruning widened by 2 months (api.py) and per-file ranges from the hydrological year (api.py). (Rows: hydrology/daily (hydrology).)
- Request bounds as for the daily hydrology values (inclusive). (Rows: hydrology/monthly (hydrology).)
- Request bounds: naive start/end taken as UTC (model/request.py), rows kept with is\_between(start, end, closed='both') (model/values.py). (Rows: meteorology/daily (synop); meteorology/daily (climate); meteorology/daily (precipitation).)
- File pruning by UTC month/year ranges (meteorology/api.py, fileindex.py). (Rows: meteorology/daily (synop); meteorology/daily (climate); meteorology/daily (precipitation).)
- Files pruned by year ranges (api.py). (Rows: meteorology/monthly (synop); meteorology/monthly (climate, precipitation).)
- Request bounds as for daily (request.py, values.py, inclusive). (Rows: meteorology/monthly (synop); meteorology/monthly (climate, precipitation).)

## ipma

A file named without a path is in the directory of the row's network, `src/wetterdienst/provider/ipma/<network>/`; `request.py` and `values.py` are in `src/wetterdienst/model/`.

- After the download, src/wetterdienst/model/values.py keeps rows with start \<= timestamp \<= end (closed both), naive start/end tagged and aware ones converted to UTC at src/wetterdienst/model/request.py. (Rows: observation/hourly.)

## lhmt

A file named without a path is in the directory of the row's network, `src/wetterdienst/provider/lhmt/<network>/`; `request.py` and `values.py` are in `src/wetterdienst/model/`.

- Framework trims inclusively. (Rows: observation/hourly (data).)

## noaa

A file named without a path is in the directory of the row's network, `src/wetterdienst/provider/noaa/<network>/`; `request.py` and `values.py` are in `src/wetterdienst/model/`.

- The request window is applied afterwards, both ends inclusive (model/values.py). (Rows: ghcn/hourly.)
- Until GH-2683 the station's base (standard, DST-free) UTC offset from tzfpy was subtracted, which stamped NYC 05:00 UTC and Tokyo 15:00 UTC the day before. (Rows: ghcn/daily.)
- Request bounds without zone are UTC, both ends inclusive (model/request.py, model/values.py), so start=end=D returns D. (Rows: ghcn/daily.)

## rmi

A file named without a path is in the directory of the row's network, `src/wetterdienst/provider/rmi/<network>/`; `request.py` and `values.py` are in `src/wetterdienst/model/`.

- Output cut inclusively (model/values.py). (Rows: every observation row.)

## wsv

A file named without a path is in the directory of the row's network, `src/wetterdienst/provider/wsv/<network>/`; `request.py` and `values.py` are in `src/wetterdienst/model/`.

- The request window is applied afterwards, both ends inclusive. (Rows: every pegel row.)

## ea

A file named without a path is in the directory of the row's network, `src/wetterdienst/provider/ea/<network>/`; `request.py` and `values.py` are in `src/wetterdienst/model/`.

- Request bounds sent as zone-less \`mineq-dateTime\`/\`maxeq-dateTime\` with a 1-day margin each side (api.py), window applied afterwards, both ends inclusive. (Rows: hydrology/15_minutes.)
- Until GH-2683 the stamps were kept as dated, 09:00 UTC for the mean. (Rows: hydrology/daily.)

## eaufrance

A file named without a path is in the directory of the row's network, `src/wetterdienst/provider/eaufrance/<network>/`; `request.py` and `values.py` are in `src/wetterdienst/model/`.

- The request window is applied afterwards, both ends inclusive. (Rows: every hubeau row.)

## geosphere

A file named without a path is in the directory of the row's network, `src/wetterdienst/provider/geosphere/<network>/`; `request.py` and `values.py` are in `src/wetterdienst/model/`.

- Request bounds converted to UTC, widened by 1 day each side and sent as UTC (api.py), then cut inclusively (model/values.py). (Rows: every observation row.)

## meteofrance

A file named without a path is in the directory of the row's network, `src/wetterdienst/provider/meteofrance/<network>/`; `request.py` and `values.py` are in `src/wetterdienst/model/`.

- Request bounds: naive start/end -\> UTC (model/request.py), filter is\_between closed='both' (model/values.py). (Rows: every observation row.)
- Period buckets picked by calendar year of start/end (observation/api.py). (Rows: observation/daily (core); observation/daily (others); observation/monthly (data).)
- Period files picked by the year of start/end moved to FU, the year of their stamps (observation/api.py). (Rows: observation/6_minutes (data); observation/hourly (core, others); observation/hourly (core); observation/hourly (others).)

## meteoswiss

A file named without a path is in the directory of the row's network, `src/wetterdienst/provider/meteoswiss/<network>/`; `request.py` and `values.py` are in `src/wetterdienst/model/`.

- Decade-chunked historical files (named by the decade of their UTC time stamps) chosen by comparing the decade with the UTC year of start/end (api.py). (Rows: observation/10_minutes; observation/hourly.)
- Until GH-2680 the year of a bound was read as written, so a request such as 2010-01-01T00:30:00+02:00 (2009-12-31 22:30 UTC) chose the 2010-2019 file and returned no rows. (Rows: observation/10_minutes; observation/hourly.)
- Output cut inclusively (model/values.py). (Rows: every observation row.)
- The files of this resolution have no decade in their names, so the request bounds choose no file by year (api.py). (Rows: observation/daily; observation/monthly; observation/annual.)

## metno

A file named without a path is in the directory of the row's network, `src/wetterdienst/provider/metno/<network>/`; `request.py` and `values.py` are in `src/wetterdienst/model/`.

- Request bounds are converted to UTC and written with strftime('%Y-%m-%dT%H:%M:%S') (api.py, \_frost\_time), which Frost reads as UTC. (Rows: every frost row.)
- Until GH-2681 they were written as the wall clock of the zone they were held in, so a bound in another zone named an instant its offset away. (Rows: every frost row.)
- The end is sent a second later, as Frost's end is exclusive (GH-2746), and the window is then trimmed by the framework's inclusive is\_between. (Rows: frost/10_minutes (data); frost/hourly (data); frost/6_hours (data); frost/monthly (data); frost/annual (data).)
- The window is then trimmed by the framework's inclusive is\_between. (Rows: frost/daily (data).)

## smhi

A file named without a path is in the directory of the row's network, `src/wetterdienst/provider/smhi/<network>/`; `request.py` and `values.py` are in `src/wetterdienst/model/`.

- Both periods (corrected-archive, latest-months) are always fetched and de-duplicated on timestamp (api.py). (Rows: every observation row.)
- Request bounds only via the framework's inclusive is\_between (model/values.py). (Rows: every observation row.)
