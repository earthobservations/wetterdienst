The History shows what happened to a weather station over its life: it may have been renamed, changed operators, moved, had its instruments replaced, or gone through periods of missing data. Each change is a timestamped record.

History is available for the observation network of DWD, the German Weather Service, only. Choose a resolution and a dataset to filter the stations, then pick one or more stations. Five sections are available: name (station and operator names), parameter (what was measured, over time), device (instruments and methods), geography (location and elevation) and missing data (gaps in the record).

## Example

Hamburg-Fuhlsbüttel is DWD station 01975: [open its history](/history?provider=dwd&network=observation&resolution=daily&dataset=climate_summary&stations=01975) for the daily climate summary, and read its sections one by one.

## Questions

### Why does a station have a history?

A station changes over its lifetime, and the history is what the provider publishes of that. It is the place to look when a series has a jump that the weather does not explain.

### Which stations have one?

Only DWD's observation network publishes one today. A request for another network is answered as not implemented.

### Can I read the same data from code?

Yes. The page asks the REST API for it, as `GET /api/history`; see [Station history](/docs/usage/station_history).
