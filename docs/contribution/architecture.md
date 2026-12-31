# Architecture

How the library is put together: what a request turns into, what a provider has to hand over, how bytes reach the
provider, and how the command line, the REST API and the MCP server sit on top.

It is an explanation for someone who is about to change the core or add a provider; the words it uses are in
[Concepts](../usage/concepts.md), the steps of adding a provider are in [Services](services.md), and the classes
themselves are in the [API reference](../library/core.md).

## The layers

Everything below `ui/` is the Python library and is usable without any of the surfaces. The surfaces add nothing to what
a request can ask for: the command line and the REST API build the same request and call the same functions of
`ui/core.py`, and the MCP tools are the REST API's endpoints called in-process (see [The three surfaces](#the-three-surfaces)).

```text
 surfaces    CLI               REST API  <--- in-process --- MCP server        app/ (Nuxt) --HTTP--> REST API
             ui/cli.py         ui/restapi.py                 ui/mcp.py
                  \               /
                   +--> ui/core.py     request models, get_stations, get_values, get_interpolate, ...
                          |
 library     Wetterdienst.resolve(provider, network)    the registry (api.py) gives the request class
                          |
             TimeseriesRequest --- all(), filter_by_*() ---> StationsResult
             model/request.py                                model/result.py
                                                                  | values()
                                                                  v
                                                       TimeseriesValues --- query(), all() ---> ValuesResult
                                                       model/values.py                          model/result.py
                          |                                 |
 providers   provider/<provider>/[<network>/]               one hook call per station and
             api.py  metadata.py  parser.py  ...            parameter (or dataset)
                          |
 base        util/network.py   fsspec, cache, retry, errors      settings.py   options.py
             io/export.py      formats and targets               core/interpolate.py   core/summarize.py
```

## Request, stations, values

A request says what is wanted, its stations result says from which stations, and a values reader then reads their
data station by station. Creating a request downloads nothing.

| Step | Call | Gives |
| --- | --- | --- |
| Request | the provider's subclass of `TimeseriesRequest` | the validated request |
| Stations | `all()` or a `filter_by_*()` | a `StationsResult` |
| Values | `StationsResult.values()`, then `query()` or `all()` | a `ValuesResult` per station from `query()`, one for all from `all()` |

<details>
<summary>The request: what it validates and what a provider sets on it</summary>

A request is a `TimeseriesRequest` (`wetterdienst.model.request`), a dataclass every provider extends. It holds
`parameters`, `start`, `end`, `periods`, the `settings` and the `options`. Its `__new__` refuses an argument that was renamed, naming
the new one, and its `__post_init__` does the rest of the validation: it turns `settings` and `options` into `Settings`
and `Options`, converts the timestamps, parses the parameters against the provider's metadata (`parse_parameters`, an
`InvalidParameterError` for an unknown one unless `on_unknown="warn"`) and resolves the periods to the set the datasets
are published under. Nothing is downloaded yet.

The provider supplies three class attributes: `metadata` (the metadata model, see [Metadata](#metadata)), `_values` (the
values class, a class and not an instance) and, optionally, `_history`. A provider can also set `_base_columns` (the
stations columns it keeps beyond `STATIONS_SCHEMA`; IMGW adds its `short_code`) and `_selects_by_period = True` (DWD
observation, derived and phenology and HungaroMet observation, whose values class reads `self.periods` to decide which
source to fetch), and override the methods that describe its releases: `_get_periods` (derive the periods from the
requested interval), `_recent_span_of` and `_now_span_of` (how far back those releases reach, which the row limit of the
REST API reads in `ui/limits.py`) and `_parse_station_id` (how the ids of the catalogue are cast to strings).

</details>

<details>
<summary>The stations: the result and its filters</summary>

**Stations.** `all()` calls the provider's `_all()`, collects the lazy frame, and lets the core shape it
(`add_resolution_and_dataset`, `shape_stations_frame`): the result is a `StationsResult`, a frozen dataclass holding
`request`, `df` (one row per resolution, dataset and station) and the private `_df_all`, `_stations_filter` and `_rank`
that say how `df` was selected. Every filter (`filter_by_station_id`, `filter_by_name`, `filter_by_rank`,
`filter_by_distance`, `filter_by_bbox`, `filter_by_sql`) starts from `all().df` and returns a new `StationsResult`; the
`StationsFilter` enum names which one it was. A provider never implements a filter.

</details>

<details>
<summary>The values: what the core does for one station</summary>

**Values.** `StationsResult.values()` builds a fresh reader with `request._values._from_stations(self)`.
`TimeseriesValues.query()` walks the selected stations one at a time and yields a `ValuesResult` per station that has
data for the window; `all()` concatenates them. For one station the core does the following, and the provider takes part
in the second step only:

1. Skip the station if the window rules it out (`_skips_station`): where the window cuts the selection, by the one rule
   of `model/station_window.py`, and, whatever the selection, if its published start is after the end of the window
   (`_begins_after_window`).
2. For each requested dataset the station has, call the provider's `_collect_station_parameter_or_dataset`: once per
   parameter, or once per dataset when the dataset is declared `grouped`.
3. Shape what came back to the long form (`shape_provider_frame`), make one row of the rows that share a reading (the
   first that has a value, with its flags), run the plausibility checks in canonical units (`model/judge.py`), cut a
   `grouped` frame to the requested parameters, convert units (unless `convert_units` is off) and drop null values
   (unless the options keep them).
4. Cut to the window, skip the station if it is empty or covered too sparsely (`min_coverage`), humanize the parameter
   names, widen if the shape is `wide`, and sort.

A station that returns nothing in the window does not count towards a `filter_by_rank` selection, so the ranked walk
goes on to the next one (`StationsResult._rank`).

</details>

**Fetch-ahead.** A provider whose files are one set per station can name them beforehand, so that the files of the
next stations are downloaded into the cache while one station is parsed.

<details>
<summary>Fetch-ahead: how it works and what limits it</summary>

A provider whose files are one set per station can name them beforehand by implementing
`TimeseriesValues._files_ahead(station_id, datasets)`, which returns a `FilesAhead` (the URLs and the cache expiry the
provider downloads them with, `ttl`, and `ttls` for the URLs it downloads with another, as a file that is final by name
is kept longer than one that is still written to). `query()` then has the files of the next `Settings.fetch_ahead`
stations (4 by default, at most 8, 0 for none) downloaded into the cache by that many daemon threads while one station
is parsed, and the provider's own download at the station's turn finds them there:
`_collect_station_parameter_or_dataset` is not changed and is still what raises, at the station it raises at. A thread
fetches the files of a station one after the other; when the walk comes to the station, it ends the file it is at and
the provider's own download, which fetches a station's files side by side, takes the rest, so a provider whose stations
have many files gains little (at the default of 4 it is not slower; with 1 or 2 stations ahead it can be). A fetch ahead
raises nothing itself, but it keeps a 429 it meets and raises it at the next station of the walk. After a failure other
than a 404 (or a failing hook) nothing more is fetched ahead for that read. A file that is missing or failed is asked
for again at its station's turn, so an outage can show up later than the first failed request, by up to twice the client timeout.

What is limited: the fetch-ahead's own connections, to `fetch_ahead` for a read and to 8 per host for all the reads of a
process (`HOST_CONNECTIONS` in `model/fetch_ahead.py`). What is not: the connections of the station in hand (the
provider's own download, which may fetch its files side by side) and those of other reads. It is off where nothing is
cached (`cache_disable`), for one station, for a provider that does not implement the hook, and for `summarize`
(`TimeseriesValues._fetch_ahead_allowed`), which stops where the data says. `dwd/observation`,
`dwd/derived`, `chmi`, `hungaromet/observation`, `imgw/meteorology` and `smhi/observation` implement it; `dwd/phenology`, `dwd/road` and `meteofrance` read files of
the whole network or of a department, which the first station downloads and the others find in the cache.

</details>

<details>
<summary>The other results: history, interpolation, summary and what they share</summary>

The other results are made the same way. `history()` builds a `TimeseriesHistory` (`model/history.py`) from the
request's `_history` and raises `NotImplementedError` when the provider has none; its hook is `_collect_station_history`.
`InterpolatedValuesResult` and `SummarizedValuesResult` share their base with `ValuesResult` and come out of
`request.interpolate()` and `request.summarize()` (see [Interpolation, summary and export](#interpolation-summary-and-export)).
The stations and values results share `ExportMixin` for their formats and targets; `HistoryResult` does not have it,
and has `to_format` for JSON on its own. What the results have in common is the `FormattableResult` protocol
(`to_dict`, `to_json`, `to_format`) of `model/result.py`, which the alerts result satisfies
too; `tests/test_formattable_result.py` holds all six to it.

</details>

## The registry

`Wetterdienst` turns a provider and a network into a request class. A new provider is in the registry or it does not
exist for the REST API, the command line and the MCP tools, which all resolve through it.

| Call | Does |
| --- | --- |
| `Wetterdienst.resolve(provider, network)` | the request class of a timeseries network; `ApiNotFoundError` if it is not in the registry, or is a standalone network |
| `Wetterdienst.resolve_standalone(provider, network)` | the request class of `dwd/radar`, `dwd/alerts` or `dwd/storm_cells`, which have no stations, no values and no metadata model (`Wetterdienst.standalone`) |
| `Wetterdienst.discover()` | what every network is (see below), without downloading anything |
| `Wetterdienst.get_provider_names()`, `get_network_names(provider)` | the names |
| `Wetterdienst.is_configured(api)`, `is_valid(api)` | whether the credentials of a provider are present, and whether the provider accepts them (this one asks the provider) |

<details>
<summary>What <code>discover()</code> reports, lazy imports and the snapshot of the registry</summary>

`Wetterdienst` (`wetterdienst.api`) is a registry and is never instantiated: `Wetterdienst(provider, network)` raises
a `TypeError` that names the replacement. `Wetterdienst.registry` maps provider and network to the dotted path of the
request class, and nothing is imported until it is asked for, so listing the registry does not import the providers.

`Wetterdienst.discover()` gives `name_short`, country, URL, `kind`, `scope`, whether a network needs credentials and has
them, and whether any dataset requires a date. A network that cannot be imported is left out with a logged warning.

`tests/test_public_surface.py` holds every network of the registry to the committed snapshot of the
Python surface.

</details>

## Metadata

Everything the core knows about a provider comes from its `metadata.py`: a nested dict that `build_metadata_model()`
(`wetterdienst.model.metadata`) validates into pydantic models, `MetadataModel`, which holds `ResolutionModel`s, which
hold `DatasetModel`s, which hold `ParameterModel`s. All of them forbid fields they do not know, so a typo in a
declaration fails when the module is imported.

- **The provider** is described by the fields above `resolutions` (`name_short`, `country`, `license`, `attribution`,
  `url`, `kind`, `timezone`, `auth`, ...). `kind` is `observation`, `forecast` or `derived`.
- **Periods and `date_required`** can be declared on the resolution and are copied to every dataset that does not
  declare its own.
- **A parameter** declares the canonical `name`, the source's `name_original` and the `unit` the source publishes. It
  does not declare a unit type.
- **Descriptions** may be declared (every level has a `description` field) and one a provider declares wins. Otherwise
  `build_metadata_model` attaches them from `wetterdienst.metadata.source_descriptions` and, for a parameter none of
  them describes, from the canonical table.
- **Access**: the models are indexable and attribute-accessible by name, which is why
  `DwdObservationMetadata.daily.climate_summary.temperature_air_mean_2m` and `("daily", "climate_summary",
  "temperature_air_mean_2m")` request the same thing.

<details>
<summary>Who reads the provider fields, and where a unit type comes from</summary>

Of the fields above `resolutions`, the `metadata` block of every REST answer reports the provider's `name_local`,
`name_english`, `country`, `copyright`, `url`, `license` and `attribution`; `Wetterdienst.discover()` reads
`name_short`, `country`, `kind`, `url`, `auth` and the `scope` of `extent`, and `date_required` from the datasets.

`coverage` reports the unit the source publishes as `unit_source` where it differs from `unit`, the target of its unit
type, which is what the values come back in.

A parameter's unit type is read from the canonical parameter table (`wetterdienst.metadata.parameter_table`)
through the canonical name, so one quantity cannot have two unit types.

</details>

The shared vocabulary lives in `wetterdienst/metadata/`: `Resolution`, `Period`, `CacheExpiry`, `UnitType`, the
canonical parameter table, the aliases and the renames. How a declaration looks is the first step of
[Services](services.md#step-1-metadata); what the canonical names mean is in the [glossary](../data/parameters.md).

## What a provider implements

A provider is a request class and a values class (and a history class where the source has one), usually in one
`api.py`, with its `metadata.py` beside it and whatever helpers the source needs (`parser.py` for the raw data,
`fileindex.py` for listings, `download.py`). The smallest complete examples are the key-less JSON providers such as
`provider/lhmt/observation/`; DWD observation (`provider/dwd/observation/`) is the largest.

The point of the contract is how little is asked: a provider hands over what the source says, and the
core does the rest.

| Hook | On | The core calls it | It must hand over |
| --- | --- | --- | --- |
| `metadata` (class attribute) | request | at construction | the `MetadataModel` of the network |
| `_values` (class attribute) | request | by `StationsResult.values()` | the values class |
| `_all()` | request | by `all()`, which every filter starts from | a `pl.LazyFrame` of the stations (rows and columns below) |
| `_base_columns`, `_selects_by_period`, `_get_periods`, `_recent_span_of`, `_now_span_of`, `_parse_station_id` | request | by the core, as described above | optional: only a provider with extra station columns or its own release schedule overrides them |
| `_collect_station_parameter_or_dataset(station_id, parameter_or_dataset)` | values | per station and per parameter (per dataset if `grouped`) | a long frame with `parameter`, `timestamp` and `value`, and `quality_flags` if the source has them |
| `_collect_station_history(...)` | history | by `history().query()` | `History` objects; optional |
| `is_configured()`, `is_valid()` | request | by `Wetterdienst.is_configured`, `is_valid` | only for a network that needs credentials |

Two of the rules are the provider's to keep:

- A connection that cannot be made is never an empty frame (see [The network layer](#the-network-layer)).
- The `value` is in the unit the metadata declares; the sentinel of the source for "no reading" is mapped to null in
  the provider, and what the source wrote is kept as a `raw:` token of `quality_flags` (`wetterdienst.model.quality_flags`).

<details>
<summary>The rows of <code>_all()</code>, and what the core does with a provider's frames</summary>

`_all()` hands over a `pl.LazyFrame` of the stations with `station_id` and, optionally, the other columns of
`STATIONS_SCHEMA`; one row per station if the provider has one catalogue (the core copies it per requested dataset), one
row per station and dataset (with `resolution` and `dataset`) if the stations differ per dataset.

- The core writes `resolution`, `dataset` and `station_id`, casts every column to its type (a naive timestamp is read as
  UTC, a zoned one converted), fills a missing optional column with null, drops any column it does not know, removes
  duplicates, cuts the window and converts units. A frame without rows, even a bare `pl.DataFrame()`, is a station
  without data.
- What cannot be made to fit is a `ProviderContractError` raised by the core: a frame without `parameter`, `timestamp`
  or `value`, a timestamp that is a text.

The columns, types and rules of the two frames are the docstrings of `_all` (`TimeseriesRequest._all`) and
`_collect_station_parameter_or_dataset` (`TimeseriesValues`), and the tables of [Services](services.md#step-2-request-class)
restate them.

</details>

`dwd/radar`, `dwd/alerts` and `dwd/storm_cells` are the exceptions: standalone networks with their own request classes
(`DwdRadarValues`, `DwdWeatherAlertRequest`, `DwdStormCellsRequest`) and results, resolved with `resolve_standalone`.

## The network layer

All HTTP goes through `wetterdienst.util.network`, which wraps fsspec's `HTTPFileSystem`. A provider does not use a
client of its own; it passes the four things it reads from the `Settings` of the request (`cache_dir`,
`fsspec_client_kwargs`, `cache_disable`, `use_certifi`) and a cache expiry. Its failures are told apart by what they
mean to a caller, and every provider must keep them apart. The functions:

| Function | Returns |
| --- | --- |
| `download_file(url, cache_dir, ttl, client_kwargs, ...)` | a `File`; a failure does not raise, it is the `File`'s `content` |
| `download_files(urls, ...)` | the `File`s of several URLs, fetched concurrently |
| `list_remote_files_fsspec(url, settings, cache_expiry)`, `list_remote_directory_fsspec(...)` | the files or the entries of a directory; they raise on a failure to read it |
| `post_file(url, ...)` | a `File` for a POST, never cached (the token endpoints) |

<details>
<summary>Caching: a time to live per caller, and a cache that is a directory of files</summary>

`CacheExpiry` (`wetterdienst.metadata.cache`) is the time to live a caller asks for: `NO_CACHE`,
`FIVE_SECONDS` to `ONE_WEEK`, `INFINITE`, and the aliases `FILEINDEX` (five minutes, for listings) and `METAINDEX`
(twelve hours, for station catalogues). `NetworkFilesystemManager` keeps one filesystem per thread and per combination of
cache directory, expiry and client arguments. With a cache it is fsspec's `WholeFileCacheFileSystem` over the HTTP
filesystem (`_LockedWholeFileCacheFileSystem`), in a directory of `cache_dir/fsspec` per expiry and per credential
(`v2-ttl-<NAME>`, with a hash of the credential headers appended for an authenticated request); `NO_CACHE` or
`cache_disable` uses the bare HTTP filesystem. Directory listings are cached separately, by fsspec's listings cache
(`FileDirCache`, in `listings_cache_location`) for the expiry the caller passes. A listings database that is locked or
busy is gone without for a minute; one that cannot be opened otherwise, with room on the volume, moves the cache of the
process to a temporary directory. `File.from_cache` says which one
answered. The cache is a directory of files, not a service: `Settings.cache_dir` says where it is, and
`wetterdienst cache` prints that path.

</details>

<details>
<summary>Expired copies: not downloaded again where the server says they have not changed (GH-5365)</summary>

An expired copy is not downloaded again where the server says it has not changed (GH-5365). The
`ETag` and `Last-Modified` of a body are kept in the record beside its blob (`_write_sidecar`), written in the same hold
of the lock as the blob is put there and bound to it by size, time and inode. An expired copy is then asked about with
`If-None-Match` and `If-Modified-Since`: a `304` starts its term anew (`_renew`), a `200` replaces it, and anything else
fails or is retried as a download does. No validators are used for a copy whose body is older than a day
(`_REVALIDATE_SECONDS`) and two of its ttls, one that is older than `refetch_before`, or one that was dropped as
unreadable; the sweep keeps an expired copy only while it has them, for one more ttl and at least an hour. A
`Last-Modified` is asked back only where it lies a minute or more before the `Date` of its response. A redirect forwards
`If-None-Match` and not `If-Modified-Since`, and a `304` counts only from the address, without its query, that gave the
copy. Directory listings are read in full as before.

</details>

<details>
<summary>Retry: what may be a blip, and nothing else</summary>

`stamina` retries what may be a blip and nothing else. A download is tried twice, a listing three times; both
retry a refused or dropped connection, a body that stopped arriving, a timeout and a 5xx, and a download also retries a
404 once, because a file index can be read minutes before the files it names. A TLS handshake the peer answers wrongly
(`WRONG_VERSION_NUMBER`, `INVALID_SESSION_ID`) is retried as well; a certificate that does not verify never is, whatever
else it says. Any other 4xx (a 429 included), a handshake the two cannot agree on and a size or time cap (`Settings.max_download_bytes`,
`MAX_DOWNLOAD_SECONDS`) are not retried.

</details>

<details>
<summary>Size: the ceiling on a download</summary>

`download_file` counts the bytes of a body as they arrive, after a `Content-Encoding` is undone, and holds
them to `util.limits.download_ceiling`: the `Settings.max_download_bytes` of the cache directory (256 MiB), or the
ceiling of a file that is larger and no mistake (`util/limits.py`, each with the measurement it stands on), or the
`max_bytes` a caller gives. The settings reach it through the cache directory they name, since every caller passes
that and none passes the settings. A value of the environment never replaces one that an argument or an assignment
gave for the same directory (`Settings._arguments`). A response of the filesystem's session is read under the default whoever reads
it (`_CappedResponse`), a listing's page included.

</details>

<details>
<summary>Cache size: which files a pass takes</summary>

`Settings.cache_max_bytes` is registered for the cache directory like the ceiling above and acted on in
`util/cache_eviction.py`, which `NetworkFilesystemManager.get` asks whether a pass is due. A pass takes the files used
least recently, never one used within about 5 minutes; a read touches the date kept beside a blob (`_note_use`), never the blob,
whose modification time that date is bound to. A reader that finds its copy gone fetches it again once
(`_LockedWholeFileCacheFileSystem._open`). The module's docstring holds the rule and its limits.

</details>

<details>
<summary>Unreadable files: which copy is dropped from the cache (GH-4957)</summary>

A body that arrived and cannot be read is dropped from the cache, so that it is not served for its
TTL (GH-4957). The body `download_file` returns is a `_ServedBody`, a `BytesIO` that tells the read in progress which copy
a reader took the bytes of (`read`, `getvalue`, `getbuffer`, iterating; not the size, not a seek).
`dropping_unreadable_downloads()` is that read, around `TimeseriesRequest.all`, each parameter or dataset a provider
collects for a station, and a history; if it ends in a failure that is the file's (`_is_failure_of_the_files`) it drops
the copy taken last, once in `_UNREADABLE_COOLDOWN_SECONDS`. A provider that parses one body after
another wraps each parse in `naming_unreadable_download()`, so that a later polars step (a column that is not there)
names that file; any other wraps nothing. A reader that catches the
failure itself, or raises a `DownloadError` for a body, calls `drop_unreadable_download`. The rules:

- **Which file.** The one whose bytes the reader took last when it failed: a read of 480 monthly files that fails on one
  drops that one, and a good file read before or fetched beside it stays, whichever order the files arrived in. A read
  that took no file's bytes drops nothing. So does a polars failure of a plan that was built earlier from several files
  and is collected after them: `scan_csv` takes the bytes of a file when the plan is built and fails when it is
  collected, after the other files were taken too (`dwd/observation` and `dwd/derived` do so), so the file taken last
  is not known to be the one that failed. A `pl.read_csv` of one body, an archive and any
  other failure are named, and so is a failure of a later step (a column that is not there) where a provider parses one
  body after another (`chmi`, `metoffice`, `imgw`, `nws`). Elsewhere such a later polars failure of a read of several
  files names none.
- **Which failures.** A failure of the file: whatever the reader raises for it (a `ValueError`, a polars error, a bad
  archive, a member the archive does not hold), but not a failure of the request (a name the provider does not have, a
  missing extra), of the network (`NoInternetError`, a timeout, a refused connection), of the machine (a full volume, no
  memory) nor a `DownloadError`, which a failed transfer of another file raises as well. A reader that raises one for a
  body that arrived and is none drops the copy itself (the NOAA hourly inventory does). An archive that is refused for
  what it holds (it unpacks past its ceiling, holds links, is compressed in a way that is not read) is a `DownloadError`
  to the caller and the file's failure here (`_UnreadableBodyError`).
- **No loop.** A file is dropped at most once in five minutes, and the cooldown is `drop_cached_file`'s own (GH-5248):
  a reader that calls it for an answer it cannot use, as `dwd/kostra`, `snotel`, `frost` or `oscar` do, is held to it
  with no more to do. `cooldown=False` is for a copy that must never stay: AEMET's, where it reports a failure of its
  own or names data that cannot be fetched (a refused key is asked once more, a lifted rate limit is seen by the next
  request) and for its credential probe; an empty answer that is asked again by every read (FMI's for a window that ended
  over 30 days ago, GH-5406, and SNOTEL's and KNMI's, GH-5407); and LHMT's body that is no day of observations. An error that another provider writes into a 200 is held like any other
  body it cannot use. A file that fails again right after it was fetched anew is a reader that cannot read a good file,
  or a provider that sends a bad one for a while: it stays, fails at no cost to the provider, and is dropped once the
  five minutes are over. A reader that reads again at once (a MOSMIX or DMO run that is no zip, a SWSMOS run, a
  storm-cell scan, a KOSTRA table) reads through the cache, so it asks the provider only where no copy is held.
- **The cache limit.** The blob, the date kept beside it and the row of the metadata file go, so the bytes the limit
  counts fall by what the file took; nothing is counted apart from the files that are there.
- **Cache off.** Nothing changes: with `cache_disable` or `NO_CACHE` no copy is held and none is dropped.

This is done where the core makes a provider's files into a frame (the list of stations, the values of a station, its
history), so every provider is covered, and for `dwd/alerts`, `dwd/storm_cells`, the NOAA hourly inventory and a body
refused for being compressed while its name does not say so. Readers that no such read covers, or that do not end it
with the failure, name the copy themselves: `smhi/observation`, `imgw/meteorology` codes, `geosphere`, `noaa/ghcn`
hourly, `dwd/pollen`, `dwd/uvi`, `dwd/swsmos`, the KML runs of `dwd/mosmix` and `dwd/dmo` (opened through the
filesystem, not `download_file`) and `dwd/radar` (an archive that does not unpack or a
`.tar` without its end blocks, an HDF5 file that does not open).
What `dwd/radar` hands to the caller's decoder is not read here: a copy of it is dropped only where it is empty or an
HTML page. Any other broken radar file stays until the source has another, asked about every five minutes, or until its
download is a day old (the RADOLAN archives, held for twelve hours, are unpacked here).

</details>

**Failures.** What a caller gets, case by case:

| What happened | What the caller gets | REST status |
| --- | --- | --- |
| no connection could be made (offline, a name that does not resolve, a refusing host) | `NoInternetError`: the URL in the message, the connection error as `__cause__` | 503 |
| the source answered badly: a 4xx or 5xx, a dropped connection, a body cut short, a timeout, a TLS failure, a refused redirect | `DownloadError(url, reason)`, the failure as `__cause__` | 502, 504 for a timeout |
| the provider answered 429 (it limits how fast the key or client may ask) | `ProviderRateLimitError`, a `DownloadError` that carries the provider's wait as `retry_after` (`Retry-After`, `RateLimit-Reset`, `X-RateLimit-Reset`; 60 seconds where none is sent); never retried | 503, `Retry-After` |
| the file is not there | a `File` with `status == 404`, whose `raise_if_exception()` raises a `DownloadError` like any other failure | 502 if raised |
| the directory is not there | `[]` from `list_remote_files_fsspec`; a `FileNotFoundError` from `list_remote_directory_fsspec` | |
| a 200 page that is no index of a directory, where a URL ending in `/` lists no file or entry (a CDN's error page, a JSON error) | `DownloadError` from both listings, never an empty list | 502 |

A provider that lets a failed file go (`note_skipped_download`) or answers from the files that arrived must raise a 429
first (`File.is_rate_limited`, then `File.raise_if_exception()`): a limit is not a file to skip, and the next file meets
it too.

<details>
<summary>Failures: rate limits, outages, refusals and what stays out of the logs</summary>

A reader that degrades to a narrower answer for a failed read (`except DownloadError`, `except Exception`)
re-raises `ProviderRateLimitError` as it does `NoInternetError`. A download that is retried by a provider's own loop
leaves a 429 out of it (AEMET's retry of its per-minute limit is the exception, decided in GH-4048), `download_files`
asks no file that was not begun once one is a 429, and the fetch-ahead of a walk keeps a 429 it meets and raises it at the next station of the
walk (`model/fetch_ahead.py`).

Both errors are `UpstreamError`s. A download that fails is stored in `File.content` and raised by
`File.raise_if_exception()`, which raises the stored `NoInternetError` as it is and wraps any other failure in a
`DownloadError`; a provider that reads `file.content` itself must `raise` a `NoInternetError` rather than answer an
empty frame, because a scheduled job cannot tell an empty frame from a source with no data. A provider for which a
missing file is an ordinary answer (a station that does not report a parameter is a 404) checks the status first and
hands the failures that are no answer to `as_outage()`, which turns them into these errors. URLs are shown without
query, fragment and user information, and credentials are removed from the errors, so a key does not reach a log.
A refused download (a 4xx but a 404) keeps what the provider answered on `File.refusal`, read from that first answer
and never asked for again: the status, the body (64 KiB and 15 s at most; `Refusal.excerpt` is the first 500 characters, the part that may be shown) and the wait. A
provider that says why in the body (Frost's 403 for too many observations, KNMI's 403 `Quota exceeded`) reads it
there; the body is no part of a message, a log line or the cache, and the key is nowhere on the `File`.

</details>

[Troubleshooting](../usage/troubleshooting.md) is the same table from the user's side.

## Settings and options

Two pydantic-settings classes, kept apart on purpose ([the user's view](../usage/settings.md)):

| | `Settings` (`wetterdienst/settings.py`) | `Options` (`wetterdienst/options.py`) |
| --- | --- | --- |
| Belongs to | the host: one per process | one request |
| Environment | `WD_*`, nested with `__` (`WD_AUTH__KNMI_EDR`) | `WD_TS_*` |
| Holds | `cache_dir`, `cache_disable`, `fsspec_client_kwargs`, `use_certifi`, `fetch_ahead`, the credentials (`auth`), and the limits, timeout and allowed hosts of the REST API (`restapi_*`) | `shape`, `humanize`, `convert_units`, `unit_targets`, `min_coverage`, `min_coverage_by`, `drop_nulls`, `station_end_tolerance_days`, and the interpolation distances and station search (`estimate_*`, `geo_*`) |
| Read by | the providers (through `request.settings`), the network layer, `ui/` | the values, the interpolation and the summary; of the providers only `metno/frost` (`station_end_tolerance_days`) and `dwd/mosmix` (`min_coverage`) |
| Passed as | `settings=` on the request (a `Settings` or a dict) | `options=` on the request (an `Options`, a dict, or none to take the environment) |
| Mutable | by assignment, which is validated | no: frozen, `replace()` makes a changed copy |

<details>
<summary>How they are read, and which of the two a new switch goes in</summary>

Both read `.env` as they read the environment, and only for names they know. The request resolves them once, in
`__post_init__`, and the results read them back through `StationsResult.settings` and `.options`. A provider that
needs a credential reads it from `settings.auth` and reports it through `is_configured()`. A switch of the provider or
the host goes in `Settings`; a per-request one is an `Options` field, which a provider reads only where the table above
says so. The `ts_*` settings of earlier releases are gone: `Settings` refuses them with an error that names the option to pass instead
(`refuse_removed_ts_settings` in `settings.py`).

</details>

## The three surfaces

The command line, the REST API and the MCP server share `ui/core.py`; the app calls the REST API. The surfaces are meant
to be one vocabulary ([one vocabulary](../usage/restapi/requests.md#one-vocabulary)): a rename on one is a rename on
all, and the parity tests below fail when they drift.

| Surface | Where | What it is |
| --- | --- | --- |
| Command line | `ui/cli.py` | a `click` group |
| REST API | `ui/restapi.py` | a FastAPI app, under `/api/v1` and the alias `/api` |
| MCP server | `ui/mcp.py` | tools generated from the REST API, at `/mcp/v1` and the alias `/mcp` |
| App | `app/` | a Nuxt application that calls the REST API |

`failure_status()` of `ui/core.py` turns an exception into the HTTP status a REST call answers:

```text
RequestError, OverflowError   400      NotFoundError            404      ConfigurationError, NotImplementedError  501
NoStationPositionsError       422      NoInternetError, ProviderRateLimitError                                     503
other UpstreamError           502 (504 if the cause was a timeout)       anything else                            500
```

<details>
<summary>What <code>ui/core.py</code> holds</summary>

**`ui/core.py`** holds what the surfaces share: the pydantic request models and their rules (which of the selectors
may be combined, which options a request takes), `get_stations`, `get_values`, `get_interpolate`, `get_summarize`, the
resolution of provider and network through the registry, and `failure_status()`, the table that turns an exception
into the HTTP status a REST call answers (the command line reads it to tell a refusal, a usage error, from an outage).

`_caller_refusal_status` adds to it the DuckDB errors of a caller's own `--sql` or `--sql-values` clause of the
command line (the REST API and the MCP tools take none), which are a 400.

</details>

<details>
<summary>The command line</summary>

**The command line** (`ui/cli.py`) is a `click` group. `stations`, `values`, `interpolate` and `summarize` are thin: they
build the request from the options, call `get_stations`, `get_values`, `get_interpolate` or `get_summarize` of
`ui/core.py` and print the result in the requested format.

</details>

<details>
<summary>The REST API and the rest of <code>ui/</code></summary>

**The REST API** (`ui/restapi.py`) is a FastAPI app whose data routes are served under `/api/v1` and, as an alias of
the current version, under `/api` (the same router is included twice), beside the routes of the server itself (`/`,
`/health`, `/ready`, `/robots.txt`). An endpoint validates its query with the models of `ui/core.py`, calls the same functions, and renders the
result through `ui/render.py` (or `ui/streaming.py` for NDJSON and CSV streams). The rest of `ui/` is what a server
needs and a library does not: `limits.py` (the refusals before anything is downloaded, from the `restapi_*` settings),
`middleware.py` (request id, timeout, concurrency, allowed hosts), `caching.py` (cache headers and `304` for the
stable answers), `readiness.py` (what `/ready` checks), `problems.py` (every failure as a problem
document), `response_metadata.py` (the `metadata` block of every answer, with the licence and attribution of the
provider), `providers.py` (the providers listing). See [REST API](../usage/restapi.md).

</details>

<details>
<summary>The MCP server</summary>

**The MCP server** (`ui/mcp.py`) has no request logic of its own: the tools are the REST API's.
`build_mcp_server(rest_app)` hands the REST app's OpenAPI document to FastMCP's `OpenAPIProvider`, with an ASGI client
that calls the REST app in-process; each data endpoint is a tool (named by `_TOOL_NAMES`, the non-data endpoints and the
radar map images excluded). What it adds is for assistants: the `INSTRUCTIONS` that tell an assistant the workflow,
shorter descriptions and input schemas, and middleware, which among other things refuses an argument a tool does not
take (`_refuse_unknown_arguments`). So validation, limits, problems and the metadata block are the REST API's, and a
change to an endpoint is a change to a tool. `_mount_mcp` in `restapi.py` mounts it at `/mcp/v1` and, as an alias of the
current version, `/mcp`; it needs the `mcp` extra and the REST API runs without it. See [MCP server](../usage/mcp.md).

</details>

<details>
<summary>The app: server rendering and the backend URL</summary>

**The app** (`app/`) is a Nuxt application that calls the REST API (its text pages are rendered on the server, its tools in the browser); it shares no code with the library,
only the contract of the OpenAPI document. It runs with `ssr: true` (GH-4668): the content, provider and documentation
pages are rendered on the server, and each tool is a thin page (header, the About panel with the tool's intro in the
HTML) around `<ClientOnly>` and a component of the tool (`app/app/components/<Tool>Tool.vue`, `SettingsBody.vue` for the
settings) that runs in the browser alone. What depends on the reader's browser (settings, media queries, the clipboard)
is drawn from the defaults until the page is the browser's (`useRenderedSettings`, `useHydratedMediaQuery`), so a page
component must not read `window`, `localStorage` or a media query at setup; `app/tests/e2e/ssr-hydration.spec.ts`
fails where the first render differs from the server's. `NUXT_API_BASE` (private runtime config `apiBase`; the old
`NUXT_PUBLIC_API_BASE` still works, deprecated) sets the backend URL. See [Web app](../web-app/index.md).

</details>

### What a tool says about itself

A tool's descriptions are written for assistants, so they are shorter than the REST API's. The REST API, its OpenAPI
document and the command line keep the full text.

- A tool keeps the types, defaults and bounds of its options. A long option description is replaced by a shorter one:
  the form of the value, an example, what is refused and what changes the answer. The defaults shown are the library's;
  a server may set others (`WD_TS_*`), which an option left out then takes.
- A tool's own description (`_TOOL_DESCRIPTIONS` in `ui/mcp.py`) is about a quarter shorter than the REST route's. It
  leaves out what the instructions and options say already and keeps what only it says: how to read a `values` answer,
  what `coverage`, `auth` and `providers` return, what an empty or a cut answer means.
- `issues` is not cut, because DWD lists at most about 48 runs (8 for MOSMIX-L and DMO icon), a tenth of the
  [40,000 characters](../usage/mcp/answers.md#the-size-of-an-answer) a tool answer may have.

<details>
<summary>The size of an <code>issues</code> answer</summary>

1,000 runs would be 19,662 characters as text and 36,255 as JSON. A test holds that size, which guards the size of a
run and of the header, not the length of DWD's listing.

</details>

## The images of the app's server

`/meteogram.svg`, `/stripes.svg` and `/warnings.svg` are routes of the app's server; what a caller sees of them is in
[Embedding](../web-app/embedding.md).

`/meteogram.svg` is the Forecast page's chart, not a second drawing of it: the model, the frame, the panels and the
ECharts option are those the page builds (`app/app/utils/meteogram-chart.ts`), and the server draws that option with
ECharts' own SVG renderer, in the process, with no browser and no canvas. A test holds the SVG it makes to the SVG of
the page's chart for the same forecast, in the light and the dark scheme, to be the same one. Its drawing queue was
measured on the built app: 200 distinct images asked for at once are answered in 1.7 s, 34 drawn and 166 refused, and a
cheap request sent meanwhile in 0.2 s; without the queue the same flood took 6.5 s and held that request for 5.6 s.

The outlines of DWD's coastal-water areas that `/warnings.svg` reads are in `app/app/utils/coastal-waters-data.ts`: 8
areas and about 1,300 points, at four decimals (about 10 m), turned from longitude, latitude to latitude, longitude and
not simplified or moved. The file is generated: `node scripts/refresh-coastal-waters.mjs` (in `app/`, with the network)
writes it and the recorded answer that `tests/unit/coastal-waters.test.ts` builds it from again, byte for byte;
`--check` fetches and fails if DWD serves something else.

## Interpolation, summary and export

Interpolation and summary (`wetterdienst/core/`) are computed from a request, not by a provider. Export writes a
stations or values result to a format or a target.

| Call | Code | Gives for the point | Needs |
| --- | --- | --- | --- |
| `TimeseriesRequest.interpolate()` | `core/interpolate.py` | a blend of the stations | the `interpolation` extra |
| `TimeseriesRequest.summarize()` | `core/summarize.py` | the nearest station that has a reading | no extra |

<details>
<summary>Which stations are read, and how far away they may be</summary>

`TimeseriesRequest.interpolate()` and `summarize()` import `core/interpolate.py` and `core/summarize.py` on demand
(`interpolate()` through `import_optional`, because it needs the `interpolation` extra: utm;
`summarize()` needs no extra), rank the stations around the point with
`filter_by_distance`, read their values through the request's own values class (as a long, humanized copy of the request,
`_for_estimating`, whatever the caller's options are) and compute one series for the point: `get_interpolated_df`
blends the stations, `get_summarized_df` takes the nearest station that has a reading. How far a station may be, per
parameter and resolution, is `Options.estimate_radius*` together with the `interpolation` property of the canonical parameter, which decides whether a
quantity is interpolated at all, and its `summary`, which decides what only `summarize` covers (a category, a count, a
phenology date: it takes the nearest station's value). The ranking is cut to the stations with a record in the window
(`hold_stations_in_reach`) on every surface; the REST API and MCP also set a check (`TimeseriesRequest._check_reach`) that
refuses a point with too many of them in reach before the first download.

</details>

<details>
<summary>Why the radius of precipitation follows the resolution</summary>

Why the radius of precipitation follows the resolution (`Options.estimate_radius_factors`): a quantity
that differs much in space does so less the longer it is accumulated. Gauge studies put the correlation length of
precipitation at roughly 8 km over ten minutes, 27 km over three hours and 33 to 94 km over a day, the upper end for
the stratiform rain of north-western Europe. The factor stops at 2.0 rather than following that up: past a day terrain
binds, not correlation (the weights are of the positions in UTM x/y alone), so precipitation
reaches no farther than temperature. It stops short at the fine end because an interpolation needs three stations around
the point, which 8 km seldom hold even in the DWD network. The factors multiply whatever
`estimate_radius_patchy` is set to, with nothing clipping the product.

</details>

**Export** (`wetterdienst/io/export.py`) is `ExportMixin`, shared by the stations and values results. It renders to a
dictionary, JSON, an OGC feature collection and GeoJSON, CSV, a plot and an image, and writes to a target named by a
connection string with `to_target`: a `file://` path (CSV, Excel, JSON, JSON lines, Feather, Parquet, Zarr or NetCDF,
by its extension), `duckdb://`, `influxdb*://`, `crate://` or any SQLAlchemy URL.

The writers are in `io/sinks.py`,
the file ones by extension and the database ones by scheme (`FILE_WRITERS`, `SINKS`).

<details>
<summary>Export: SQL filter, missing dependencies, file metadata and extras</summary>

`filtered_by_sql` filters a result
with DuckDB (`io/sql_filter.py`). Each writer imports its dependency when it is used (`import_optional`) and raises
`MissingDependencyError`, naming the extra, if it is not installed. A Parquet, NetCDF or Zarr file carries the
`metadata` block of the REST API, which `io/file_metadata.py` takes from `ui/response_metadata.py`, and `with_metadata`
writes it beside any other file. The optional dependency groups are listed under
`[project.optional-dependencies]` in `pyproject.toml`; among them are `export`, `sql`, `duckdb`, `excel`, `plotting`
(image export), `influxdb`, `cratedb`, `postgresql`, `mysql`, `interpolation`, `restapi`, `mcp`, `bufr` and `radar`. See [Export](../usage/export.md) and [Interpolation & Summary](../usage/interpolation.md).

</details>

## Where tests and snapshots hold what

A contract is held by a committed file and a test that compares the code to it, so that a change shows as a diff in the
pull request. Regenerate with the task named, after an intended change only, and read the diff.

| Part | Held by | Regenerate with |
| --- | --- | --- |
| The REST contract | `tests/ui/openapi.snapshot.json` (`test_openapi_snapshot.py`) | `uv run poe openapi:snapshot` |
| The `--help` of every command | `tests/ui/cli/help.snapshot.txt` | `uv run poe cli:snapshot` |
| The public surface of the Python API | `tests/public_surface.snapshot.json` | `uv run poe surface:snapshot` |
| The parameter tables generated into provider pages (names, units, order) | `tests/metadata/generated_tables.snapshot.json` | `uv run poe metadata:snapshot` |
| Those four together | | `uv run poe contracts:snapshot` |
| What the last release offered (OpenAPI, CLI, Python surface, MCP tools, parameters) | `tests/ui/openapi.baseline.json`, `tests/baselines/*.baseline.json` | `uv run poe contracts:baseline`, in a release commit only |
| The parameters of 0.139.0 that are gone | `tests/metadata/gone_since_0_139_0.json` | `uv run poe renames:baseline` |
| The frames the core hands out for every offline provider test | `tests/provider/frames.snapshot.json` | `uv run poe frames:snapshot` |
| A provider's station catalogue and values, offline | `tests/provider/station_catalogue_stubs.py`, `tests/provider/value_stubs.py` (a provider without one is named with the reason) | by hand |
| Physical plausibility of every value | `src/wetterdienst/model/plausibility_ranges.py`, the one table every network is judged with, read by `tests/provider/physical_ranges.py` | by hand |
| Licence and attribution in every answer | `tests/ui/test_response_metadata.py` | by hand |
| The documentation (provider pages, settings, samples) | `tests/test_docs.py`, `tests/test_docs_samples.py` | by hand, see [Writing the documentation](documentation.md) |

The surfaces are held to each other by `tests/ui/test_surface_parity.py` (one request, one answer on the library, the
command line and the REST API), `test_name_parity.py`, `test_window_parity.py` and `test_options_parity.py`, and the
MCP endpoint by `test_mcp_versioning.py`. The network layer's failure semantics are tested in `tests/test_offline.py`
(every provider raises `NoInternetError` offline) and `tests/util/test_network*.py`.

Tests that need the internet carry the `remote` marker, and an unmarked test is refused a connection by
`tests/conftest.py`; run `uv run poe "test:offline"` to check a new test. See [Development sandbox](development.md).
