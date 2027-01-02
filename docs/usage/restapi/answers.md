# The answer and its metadata

What a JSON answer says about itself: where the data is from, what was asked, and what is missing.

The JSON of `stations`, `values`, `interpolate`, `summarize` and `history`, and the GeoJSON of the first four, carry a
`metadata` block next to
the data, always. So do `issues`, `alerts`, `providers`, `station-ids` and the other data answers, with smaller blocks
where noted below.

## Example

```bash
curl -G "https://wetterdienst.eobs.org/api/v1/values" \
  -d "provider=dwd" \
  -d "network=observation" \
  -d "parameters=daily/climate_summary/temperature_air_mean_2m" \
  -d "stations=01048,99999" \
  -d "timestamp=2020-01-01"
```

The answer, shortened:

```json
{
  "metadata": {
    "request": {"stations": {"filter": "by_station_id", "count": 1, "ids": ["01048"]}},
    "counts": {"stations": 1, "rows": 1},
    "warnings": [{"code": "unknown-station", "message": "No station with station_id 99999 ..."}]
  },
  "values": [{"station_id": "01048", "timestamp": "2020-01-01T00:00:00.000000+00:00", "value": 2.4}]
}
```

<details>
<summary>The whole answer</summary>

```json
{
  "metadata": {
    "api_version": "1",
    "schema_version": "1",
    "retrieved_at": "2026-12-24T21:23:00.600341+00:00",
    "data_updated_at": "2026-06-17T10:15:09.000000+00:00",
    "provider": {
      "name_local": "Deutscher Wetterdienst",
      "name_english": "German Weather Service",
      "country": "Germany",
      "copyright": "© Deutscher Wetterdienst (DWD), Climate Data Center (CDC)",
      "url": "https://opendata.dwd.de/climate_environment/CDC/",
      "license": {
        "spdx_id": "CC-BY-4.0",
        "name": "Creative Commons Attribution 4.0 International",
        "url": "https://creativecommons.org/licenses/by/4.0/"
      },
      "attribution": "Source: Deutscher Wetterdienst"
    },
    "producer": {
      "name": "wetterdienst",
      "version": "0.208.0",
      "repository": "https://github.com/earthobservations/wetterdienst",
      "documentation": "https://wetterdienst.eobs.org/docs",
      "doi": "10.5281/zenodo.3960624"
    },
    "processing_note": "Processed by wetterdienst: the provider's data was reshaped into a uniform table, and its units converted where they differ.",
    "request": {
      "provider": "dwd",
      "network": "observation",
      "parameters": ["daily/climate_summary/temperature_air_mean_2m"],
      "periods": ["historical"],
      "start": "2020-01-01T00:00:00.000000+00:00",
      "end": "2020-01-01T23:59:59.999999+00:00",
      "stations": {"filter": "by_station_id", "count": 1, "ids": ["01048"]}
    },
    "counts": {"stations": 1, "rows": 1},
    "crs": {
      "code": "EPSG:4326",
      "name": "WGS 84",
      "axis_order": "longitude, latitude",
      "elevation": "metres above mean sea level"
    },
    "warnings": [
      {
        "code": "unknown-station",
        "message": "No station with station_id 99999 for the requested parameters and periods of DwdObservationRequest."
      }
    ]
  },
  "values": [
    {"station_id": "01048", "resolution": "daily", "dataset": "climate_summary", "parameter": "temperature_air_mean_2m", "timestamp": "2020-01-01T00:00:00.000000+00:00", "value": 2.4, "quality_flags": "10"}
  ]
}
```

</details>

## The metadata block

| Member | What it says |
| --- | --- |
| `api_version`, `schema_version` | the version of the API, and of this block |
| `retrieved_at` | when the answer was made, UTC. Whether it came from the cache is not told |
| `data_updated_at` | when the source last updated the data; `null` where there is none to give |
| `provider` | the provider, its licence and credit line |
| `producer` | wetterdienst, its version, links and DOI |
| `processing_note` | what wetterdienst did to the data |
| `request` | the request as resolved, not as typed |
| `counts` | stations and rows in the answer |
| `crs` | the reference system of every position |
| `warnings` | what the answer is missing but did not fail on, see [Partial answers](partial-answers.md) |

<details>
<summary>Licence and credit line</summary>

- `provider.license` is the terms the provider publishes its data under: `spdx_id` (the identifier in the
  [SPDX list](https://spdx.org/licenses/), or an expression such as `CC-BY-4.0 AND NLOD-2.0` where the provider names
  two, as MET Norway does), `name` and `url`. `url` is the licence, or the provider's page that states it.
- `spdx_id` is `null` where the terms have none (ECCC's data server end-use licence, AEMET's legal notice, IPMA's
  statement that the data may be reused with the source named).
- The whole of `license` is `null` where the provider states no terms that could be read. No provider does at present;
  it is then for the user to ask.
- `provider.attribution` is the credit line to give, in the provider's own words where it states one (DWD's
  "Source: Deutscher Wetterdienst"), else its name as the rights holder; `null` where the provider states or asks for
  none. **Cite `attribution`.** `copyright` is the rights holder's notice, for information.
- `provider.dataset_dois` is there where the provider states a DOI for a dataset you asked for: a list of `resolution`,
  `dataset` and `doi`. Compact text has it in a `cite:` line. Which datasets have one is on
  [licences and credit lines](../../data/provider/licenses.md#datasets-with-a-doi).
- All providers are listed with licence and credit line on
  [licences and credit lines](../../data/provider/licenses.md).

</details>

<details>
<summary>The processing note</summary>

- It is the same for every provider and licence (`statistics`, `storm-cells`, `kostra`, the radar and `station-ids` add
  sentences of their own): "Processed by wetterdienst: the provider's data was reshaped into a
  uniform table, and its units converted where they differ." Licences such as CC BY ask that changes be indicated.
- `interpolate` and `summarize` add "The values were selected or calculated from the provider's readings.".
- It is on every answer that holds provider data (`issues` and `alerts` too, not `providers` or `coverage`), whatever
  `with_metadata` says. It states what was done: it does not replace the credit line, and it is not legal advice about
  what your licence asks of you.
- Where it does not go is on [licences and credit
  lines](../../data/provider/licenses.md#what-wetterdienst-does-to-the-data).

</details>

<details>
<summary>The members of request, counts and crs</summary>

- `request`: `daily/kl` is the list of parameters it means, `periods` the periods read, `start` and `end` the window
  applied in UTC (`null` without one).
- `request.stations`: `filter`, `count` and `ids`.
    - `filter` is `all`, `by_station_id`, `by_name`, `by_rank`, `by_distance`, `by_bbox`, `by_region`, `by_wmo_id`,
      `by_wigos_id` or `by_icao_id`.
    - `ids` is given for up to 100 stations, else `null`; read the `station_id` column of the body instead.
- `interpolate` and `summarize` add two members:
    - `request.elevation`: the elevation in metres of the point the values were made for. It is the one given, or that
      of the `station` naming the point; `null` for none.
    - `request.elevation_corrected`: the parameters (`resolution/dataset/parameter`) whose readings were brought from
      each station's height to it. Only quantities that fall with height (air temperature at 2 m, the dew point, pressure at station
      height) are.
    - A parameter that is not listed was not corrected, whatever `elevation` says.
- `counts.rows` counts the items of `values` (one per timestamp in the wide shape), the stations listed, or the
  histories.
- `counts.stations_matched` is on a list of `stations` and on [`station-ids`](station-ids.md): the stations that match
  the request. `stations` is fewer where a `rank` kept the nearest (or best), or a tool's 40,000 characters cut the list
  (`answer-truncated`). It is in the `end` line of `format=ndjson` too.
- `crs`: WGS 84, longitude before latitude in a GeoJSON position, elevation in metres above mean sea level.
- Where the answer is not about stations (`alerts`, `storm-cells`, `kostra`, `radar/frames`), `request.stations` is
  `null`, `counts.stations` is `0` and `counts.rows` counts what is listed.
- `issues` names its one station, and `counts.rows` counts the runs.
- `providers` has a smaller block: `api_version`, `schema_version`, `retrieved_at`, `producer`, `warnings` and the
  counts of providers, networks and different parameters. The terms are those of each provider it lists.
- `station-ids` has a `providers` list in place of the one `provider`, as its answer holds several.

</details>

## When the data was updated

`data_updated_at` is the newest date the source gives the files the answer was read from. It is not when the data was
fetched (`retrieved_at`), and never `retrieved_at` in its place.

| Source | What the date is |
| --- | --- |
| dated files (DWD observations and derived, phenology, POI and road, CHMI, HungaroMet, IMGW, IPMA, MeteoSwiss, NOAA GHCN, Météo-France SYNOP) | when the source last wrote the file (`Last-Modified`) |
| `meteofrance/observation` | the newest `last_modified` data.gouv.fr gives the files |
| a forecast (`dwd/mosmix`, `dwd/dmo`, `dwd/swsmos`) | the model run, not the file; `retrieved_at` less it is the age of the run |
| `dwd/pollen`, `dwd/uvi` | when DWD last wrote the one file it serves |
| `dwd/alerts` | the newest `sent` of all warnings of the snapshot |
| `storm-cells`, `kostra` | the date of DWD's file |

It is `null` where the source states no date, for the radar, for a list of stations, and for a `ndjson` or
`csv` of `values` that is read station by station (no `sort` or `first`).

<details>
<summary>Which networks state none, caches and copies</summary>

- A file written daily is dated daily, whether or not a value in it changed: the date says how current the copy is, not
  that the readings are new. A `Last-Modified` that is not earlier than its own `Date` (a server that sends the time of
  the request) or is not a date gives none, and the request's date is never taken for it.
- A file counts only where rows of it are in the answer, see the next fold.
- Networks whose source states none and whose responses carry no `Last-Modified` of a file give `null` (FMI and SMHI
  send
  the time of the request), as do those that need credentials and are not examined (AEMET, KNMI, MET Norway,
  Met Office). A snapshot without a warning has none either.
- A streamed answer writes its head before the stations are read, so it says `null` and leaves the header out; a JSON
  answer of the same request has the exact date. The NDJSON of the command line renders the whole result at once and has
  it.
- An answer made from the cache has the date of the copy it was made from, however old.
- A copy cached before the library kept dates has none until it expires (12 hours at most for DWD, CHMI, IMGW, IPMA,
  MeteoSwiss and NOAA) or the cache is cleared. `meteofrance/synop` downloads its finished years once more.
- `meteofrance/observation`:
    - its listing is cached for 12 hours, so the date may lag by up to that time;
    - a copy older than the listing's date is fetched again, and replaced only once the new one has arrived;
    - where the host does not answer, an archive file cached for good (the years before last) is read from the older
      copy, with that copy's date;
    - an expired file of the current period (cached 5 minutes) is not served stale: the request fails.
- For a file, `retrieved_at` less `data_updated_at` is how long ago the source wrote it, not how old the readings are.
- Python results have `data_updated_at`; `to_dict`, `to_json` and `to_ogc_feature_collection` with
  `with_metadata=True` carry it in `metadata` next to `provider`, `producer` and `processing_note`.
- A result cut by `filtered_by_date` or `filtered_by_sql` keeps the date of the result it was cut from, newer files
  whose rows were cut away included, and has none where no row is left. A history has none.
- Which networks state a date, and why the others do not, is `DATA_UPDATED_STATED` and `DATA_UPDATED_NOT_STATED` in
  `tests/ui/test_response_metadata.py`.

</details>

<details>
<summary>Which files count</summary>

- Not counted:
    - a file that failed, or holds no row of the station;
    - one whose rows all lie outside the window, or that holds only parameters not asked for;
    - one whose rows another file took the place of (DWD's recent archive where the historical one has the same stamps);
    - with `drop_nulls` (the default), one with only rows without a value.
- The provider decides this on the frame it hands to the core. Two things stay out of its sight, and such a file still
  counts:
    - a value the core reads as null although the provider handed it over as text;
    - the stamp of `dwd/observation`, shifted by an hour for an archive DWD writes in MEZ: a window that begins or
      ends within that hour can count it or leave it out wrongly.
- `dwd/observation` and `dwd/derived` decide it for the archives of a period together, and a forecast counts where one
  of its steps is in the answer.

</details>

## With metadata

`with_metadata=true` adds two members to the block, and a `settings` block next to `metadata` for `values`,
`interpolate` and `summarize`.

| Member | What it holds |
| --- | --- |
| `parameters` | each parameter read: `resolution`, `dataset`, `name`, `name_original`, `description`, `unit_type`, `unit`, `unit_symbol`, `aggregation`, `timestamp_position` |
| `quality` | what the `quality_flags` of a reading hold |

<details>
<summary>Units, quality flags and the settings block</summary>

- `unit` is by name (`degree_celsius`) with its symbol (`°C`), as `glossary` has them. It is the target of the
  `unit_type` (set by `unit_targets`) where `convert_units` is on, else the unit the source publishes.
- What `aggregation` and `timestamp_position` mean is under [Aggregation and timestamp
  position](../../data/parameters.md#aggregation-and-timestamp-position-in-the-answers); `null` is not stated.
- `quality.format` says what the flags hold.
- `quality.source_flags` lists the flags of the parameters read, whose code is the first token of `quality_flags`, each
  with its own `codes` (`null` where the source lists none). The daily `climate_summary` has `qn_3` for wind gust and
  mean wind speed and `qn_4` for the rest.
- `quality.legend` says what each kind of token means, in the order of the column. An entry has:
    - `kind`: `zone` for `zone:mez`; `null` for the source's own flag, which comes first and has no prefix;
    - `written`: such as `zone:<mez|mez-1973-75|mez-local-mean-time|woz>` or `raw:<text>`;
    - `meaning` and, for a closed set, `codes`: DMI's `validity:true`/`false`, IMGW's `8`, `9`, `Z`, `11`, CHMI's `0`
      to `5`, the MADIS flags of the NWS, Frost's codes, DWD's QN levels (`codes` `null` where DWD
      describes none).
- Where the source tells the codes itself (GHCN) the `meaning` names whose they are and `codes` is `null`. A network
  with
  no flag of the source has `source_flag_note`, which says that this library carries none (`null` where it does).
- The `settings` block is named as the query parameters are. [Ask about the server](server.md#settings) shows the
  settings without a request.
- `interpolate` and `summarize` also report what the server sets alone for them: `min_coverage`, `min_coverage_by`,
  `drop_nulls` and `estimate_radius_factors`.

</details>

## Stations in the answer

`with_stations=true` adds the stations' metadata to `values`, `interpolate`, `summarize` and `history` (`stations` is the stations
already).

<details>
<summary>Which stations are listed</summary>

- In `values` the `stations` block lists the stations that have rows, one entry for each resolution and dataset with
  rows
  (a row of nulls is a row, so a station read with `drop_nulls=false` is listed). Those are the stations of
  `metadata.request.stations.ids`, `counts.stations` and the GeoJSON.
- Where the wide shape merged several datasets of a resolution into one row, the block has an entry for each dataset,
  and
  the GeoJSON one feature for the station.
- A station of the request with no rows is not in the block, and the block is empty where there are no rows. A warning
  says why, see [Partial answers](partial-answers.md#stations-without-rows).
- Without one, compare `metadata.request.stations.ids` (up to 100, padded: `1048` is `01048`) with yours, or ask
  `stations` for it without `timestamp`.
- The `history` block lists the stations of the request.
- Where the stations were selected by a point (`latitude` and `longitude` with `rank` or `distance`), each station of
  `values` and `history` has `distance`, its kilometres from the point.
- `interpolate` and `summarize` list the stations once for each dataset, each with `distance` (km) and
  `elevation_difference` (m); the GeoJSON always lists them. The rows name their stations by id (`taken_station_ids`,
  `taken_station_id`), see [Interpolation](../interpolation.md#which-stations-an-answer-was-made-from). A CSV holds the
  rows only.

</details>

## GeoJSON

`format=geojson` is one RFC 7946 `FeatureCollection` on `stations`, `values`, `interpolate`, `summarize`, `alerts` and
`storm-cells`, so QGIS, geopandas and Leaflet open the body as it is.

```json
{"type": "FeatureCollection", "metadata": {...}, "features": [...]}
```

- The station of a feature is `properties.station_id`, as in JSON and CSV. Its `values` (and, for an estimate, its
  `stations`) are members of the feature next to `properties`.
- `metadata`, and `settings` with `with_metadata=true`, are foreign members next to `features` (RFC 7946, 6.1).
- Releases up to 0.205.0 nested the collection in `data` and named the station `properties.id`, see
  [Migrating](../migrating.md#rest-api).

## The same in headers

A format with no body for the block carries it in headers, and so does every JSON answer of a data route (`providers`,
`coverage` and `glossary` send fewer).

| Header | Value |
| --- | --- |
| `X-Wetterdienst-API-Version`, `X-Wetterdienst-Schema-Version` | `api_version` and `schema_version` |
| `X-Wetterdienst-Retrieved-At` | `retrieved_at` |
| `X-Wetterdienst-Data-Updated-At` | `data_updated_at`; left out where `null` |
| `X-Wetterdienst-Provider` | the provider's English name |
| `X-Wetterdienst-License` | SPDX identifier, else name; left out without a licence |
| `Link` | `<licence url>; rel="license"`; left out without a licence |
| `X-Wetterdienst-Attribution` | the credit line; left out without one |
| `X-Wetterdienst-Processing` | `processing_note` |
| `X-Wetterdienst-Stations`, `X-Wetterdienst-Rows` | the `counts` |
| `X-Wetterdienst-Stations-Matched` | `counts.stations_matched`, on `stations` and `station-ids` |
| `X-Wetterdienst-Groups-Matched` | `search.totals.groups_matched`, on `statistics` |
| `X-Wetterdienst-Warnings` | the `code` of each warning, comma-separated; left out without |
| `X-Wetterdienst-Truncated` | the `answer-truncated` message of an MCP tool's answer |
| `X-Wetterdienst-Forecast-From-Now` | the `forecast-from-now` message of an MCP tool's answer |
| `X-Wetterdienst-Timeout-Partial` | the `timeout-partial` message, see [an answer in part](limits.md#an-answer-in-part) |
| `X-Wetterdienst-Elevation`, `-Elevation-Corrected` | `request.elevation` and `elevation_corrected` of estimates |

<details>
<summary>Text in headers, and what CSV has</summary>

- A text with more than ASCII (such as "© Météo-France"), or a character a header cannot carry, is percent-encoded
  UTF-8; `urllib.parse.unquote` reads it back.
- The CSV and image formats are otherwise the data alone.
- `provider.dataset_dois` has no header: the DOI is in the block and in compact text only.
- The command line prints the block in its JSON and GeoJSON as REST does, and nothing of it in CSV. The MCP tools return
  the REST answer, and so the block.
- `X-Wetterdienst-Elevation` and `-Elevation-Corrected` are left out where the value is `null` or empty.
  `X-Wetterdienst-Timeout-Partial` is cut to about 1,000 characters over HTTP (the first stations, how many more, and
  where the rest is); a tool is given it whole.

</details>

## Compact text

`format=compact` is a header and tables instead of JSON, a fraction of its size. [Compact text](../compact.md) has the
grammar and lists the routes that answer it.

- It is one body, not streamed, sent with the same headers, and `providers`, `coverage`, `glossary` and `history`
  revalidate it with an `ETag` of its own (the minute of `# retrieved:` is not part of the tag).
- Routes it does not list refuse it as an unknown `format`.

<details>
<summary>Sizes and limits of the compact answers</summary>

- `values`, `stations`, `interpolate` and `summarize` are held to the `rows` [limit](limits.md) as `json` is; `csv` and
  `ndjson` of `values` and `stations` are [streamed](streaming.md), `compact` is not.
- `shape` and `with_stations` do not apply to `values`, `interpolate` and `summarize`; `with_metadata` adds tables.
- `providers` answers it with the cache headers of the JSON, `coverage` too. A route is not cut; a tool is.

</details>

## The command line

The command line renders through the same function, so the same request gives the same body:
`wetterdienst values ... --with-metadata=true` writes the `settings` block, `--pretty` the indentation `pretty=true`
does, and every command that prints JSON prints the `metadata` block.
