# Name stations and time

How a request says which stations and which time window, on every surface alike.

The REST API, the [command line](../cli.md) and the [MCP tools](../mcp.md) spell a request the same way, so what is
learnt on one holds on the others.

```bash
curl -G "https://wetterdienst.eobs.org/api/v1/stations" \
  -d "provider=dwd" \
  -d "network=observation" \
  -d "parameters=daily/climate_summary" \
  -d "name=Dresden" \
  -d "rank=1"
```

## One vocabulary

| Rule | What it means |
| --- | --- |
| Same names | query parameters and MCP arguments use `_` (`name_threshold`), command options `-` (`--name-threshold`) |
| Lists are plural (`wmo_id`, `wigos_id`, `icao_id` and `region` aside) | `parameters`, `periods`, `stations`, `sections`, and `resolutions` and `datasets` of `coverage` |
| Lists are comma-separated | `stations=01048,04411` and `--stations=01048,04411` |
| Booleans | `true`, `1`, `yes`, `on`, `t`, `y` or an opposite, in any case; nothing else |
| One value is singular | `station` of `interpolate`, `summarize` and `issues`; `parameter` of `glossary` |
| No unknown parameters | a parameter an endpoint ignores is not one of it: it is a 422 |

<details>
<summary>The finer points of the spelling</summary>

- The mapping of names is only `_` to `-`. A test holds every parameter of every request to it: a parameter has an
  option
  and an argument of its name and type, or is written down with the reason it has none (`--target` writes to a file,
  which REST does not).
- The underscored spellings of the command line, `--convert_units` and the like, are refused with an error that names
  the hyphenated one.
- On the routes that took `station` for `stations` in 0.139.0 (`stations`, `values`, `history`) it is refused with
  `station was renamed to stations`. A name a route never had is no rename, only an unknown parameter.
- The key given more than once (`stations=01048&stations=04411`) is read as the same list, and is not documented. The
  command line takes the last of an option given twice.
- On the command line a boolean option without a value is on (`--pretty`, `--all`); `--pretty=false` says it outright.
- `stations` takes no `lead_time` or `issue`: the stations of a forecast network are the same for every run.
- `debug` was once a parameter of every data endpoint and set the log level of the whole server. It is refused with a
  422 that says it was removed. The operator sets the level: see [Run it for others](running.md#logging). The
  command line keeps its own `--debug`.

</details>

## Which stations

Name stations in exactly one way. None, or two, is refused on every surface.

| Way | Parameters |
| --- | --- |
| all | `all` |
| ids | `stations` |
| international ids | `wmo_id`, `wigos_id`, `icao_id` |
| name | `name` |
| region | `region` |
| point | `latitude` and `longitude`, with `rank` or `distance` |
| box | `left`, `bottom`, `right`, `top` |

The refusal names the alternatives: `Cannot be combined with name, give exactly one of all, stations, wmo_id,
wigos_id, icao_id, name, region, (latitude and longitude) or (left, bottom, right and top)`. It is a 422, a tool error
or a usage error. [The OpenAPI document](versioning.md#the-openapi-document) states the alternatives too.

## Names

`name=Dresden` is matched fuzzily, without case or diacritics: `Köln`, `Koln` and `koeln` are one name.

| Endpoint | Gives |
| --- | --- |
| `stations` | the best five matches, to choose from |
| `values` | the one best match, as the library's `filter_by_name` does |

`rank` sets another number for either.

<details>
<summary>How a match is ranked</summary>

- A station is one match however many datasets it has; two stations that share a name are two.
- A name that holds the whole query as a run of whole words (`Bayern` in `Bayern: Mainfranken`, not `Sachsen` in
  `Niedersachsen`) matches at any threshold below 1 and comes first.
- Then, below a threshold of 1, the stations found by [another name of their place](../python-api/select.md#by-name) (`Munich` for
  München, `Cologne` for Köln).
- Then the names that are only similar, the best match first.
- Equally good matches (the same score; for another name of a place, the same place and both or neither named exactly
  as it) are ordered by the records the station list states:
  1. with a `timestamp`, the record that covers more of the window;
  2. a station that still reports, counted as the [row estimate](limits.md) counts it (its list end is at most a week
     old, two months for monthly data, two years for annual);
  3. the longer record;
  4. the closer whole name (the nearer station, for another name of a place), then the station id.

  Where the window reaches up to today (it ends today, later, or no further back than that lag, the shortest of the
  resolutions asked for), steps 1 and 2 change places: `timestamp=1900/2026` takes the station that still reports, not
  one with a longer record that has stopped.

  A station list without dates is ordered by the last step alone.
- Where the station read holds no values of a parameter, the first `parameter-without-rows` warning (or
  `station-skipped`, with `min_coverage`) names up to five of the other equally good matches with the years of their
  records; `from 1950` is a record the list states no end for. A window that holds no date of a monthly or annual value
  names none, as no station would have one.
- With a `timestamp` the name is matched among the stations that have a record in that window, so the best match is not
  a station that closed before it while one of the same name is open. A window that no station of the name covers is an
  empty result. `filter_by_name` does the same with the `start` and `end` of its request.

</details>

## Ids

An id the network has no station for is left out and named in a warning; the request goes on with the others.

- If none exists, the result is empty.
- The one reference `station` of `interpolate` and `summarize` is a lookup, not a list: unknown, it is a 404.

<details>
<summary>WMO, WIGOS and ICAO ids, and a lookup that was cut short</summary>

- `wmo_id=10381`, `wigos_id=0-20000-0-10381` and `icao_id=EDDH` each take a comma-separated list and select every
  station that has one of them, which is more than one where an id is on several. The library's `filter_by_wmo_id`,
  `filter_by_wigos_id` and `filter_by_icao_id` do the same.
- They are read as the station columns write them (`1001` is `01001`, `eddh` is `EDDH`, `0-056-101-01002` is
  `0-56-101-01002`). Anything else is a 422 that names the notation.
- An id no station has is named in an `unknown-station` warning. A provider that publishes no such ids finds nothing.
- For `dwd/observation`, `dwd/derived` and `hungaromet/observation`, an unknown `station` is a 502 instead of the 404
  where a directory of the lookup was skipped, see [Partial answers](partial-answers.md#a-directory-that-is-missing).
- [Look up station ids](station-ids.md) finds the stations that carry an id at every provider.

</details>

## Regions

`region=Hamburg` selects every station the provider lists under that region (a comma-separated list for several).

- The region is the source's own word, compared whole: case, accents, transliteration and hyphen against space do not
  matter. `Hesse` is no `Hessen`.
- An unknown region, or a network whose stations have no region, is a 400 `request-refused`, not an empty result.
- `interpolate`, `summarize` and `history` take no `region`.

<details>
<summary>What a region is, and when the answer is a 502</summary>

- It is the `region` column of the stations: a state, province, canton or département, spelt as the source spells it
  (DWD's `Hamburg`, `HH` on `dwd/road`, Hub'Eau's `FINISTERE`). DWD's `Hamburg` is twelve stations of `daily/kl`, nine
  on land and three at sea, each named with its position in the answer.
- The refusal names the region, the closest ones and the regions there are (twenty at most, and how many more), and how
  many stations have none. Where the stations of the parameters have no region (the forecast networks of DWD,
  `smhi/observation`, `imgw`, ...; see [the Python API](../python-api/select.md#by-region)) it says so.
- An empty list of stations has no region to refuse: the result is empty.
- Where the lookup skipped a directory of the provider's server that may hold the region, an unknown region, a list
  without stations and a list without regions are a 502 that names the directory. A region must be complete to be
  right: the refusal would state as a fact what the skipped directory may hold. A box, a distance, `all` and a name
  answer the stations found, with `file-skipped`.
- A `values` request is counted against the [limit of stations](limits.md) as any other, and its refusal says to name
  fewer regions or the stations by id.

</details>

## Time window

`timestamp` is a date or an interval, as on [Get values](values.md#time-windows). On `stations` it also narrows the
list to the stations whose record overlaps it.

<details>
<summary>Which stations a window leaves out of a listing</summary>

- A station that started after the window, or ended before it by more than a buffer, is left out. The buffer is there
  because a source publishes the end of a station that still reports with a lag.
- The buffer is 2 days up to daily data, 62 days for monthly and 732 for annual. The start is compared exactly; for
  `eccc/observation` the station's `FIRST_DATE` is compared instead, as its list start is after the first value of most
  stations. A station whose start or end is not published is kept.
- `station_end_tolerance_days` sets the buffer in days (0 to 3660) for every resolution. Left out it is the default
  above, or the server's `WD_TS_STATION_END_TOLERANCE_DAYS`. `0` compares the end exactly.
- It applies to `stations` and to `values` with a `name`, as `filter_by_name` applies the option of the same name, and
  `values` reports it in the `settings` block.
- With a point and `rank`, the window leaves out stations before the nearest are taken.
- `values` and `statistics` also read only the stations that can have data in the window, by a fixed lag: see
  [Limits](limits.md#which-stations-are-read).

</details>

## Empty results and timestamps

- An empty result (a window without readings, a name nothing is called) is a 200 with an empty `values` or `stations`;
  on the command line exit 0 and the sentence on stderr. A 4xx or a non-zero exit means the request failed.
- Every timestamp in a JSON or GeoJSON body of `values`, `stations`, `history` and `alerts` is ISO 8601 in UTC, to the microsecond, with its offset, for instance
  `2026-09-01T00:00:00.000000+00:00`. The command line writes it alike, and so do the MCP
  tools in JSON (their compact text shortens it). The [radar](radar.md) routes write seconds and a `Z`.
