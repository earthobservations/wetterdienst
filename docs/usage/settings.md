---
file_format: mystnb
kernelspec:
  name: python3
---

# Settings and options

## Overview

Wetterdienst keeps two kinds of configuration apart:

- **Settings** (the `Settings` class) belong to the host: the cache, the network client, the
  credentials. They are the same for every request a process makes and are read by the providers.
- **Options** (the `Options` class) belong to a request: how its values come back (shape, units,
  names, skipping of empty stations) and how far a station may be to be interpolated from. A
  request takes them as `options=`, so two requests of one process can differ in them.

```python
from wetterdienst import Options, Settings
from wetterdienst.provider.dwd.observation import DwdObservationRequest

request = DwdObservationRequest(
    parameters=[("daily", "kl")],
    settings=Settings(cache_disable=True),  # the host
    options=Options(shape="wide"),  # this request
)
```

Both read the environment, and `.env`, the same way. The variables of the options keep their
`WD_TS_` prefix, so `WD_TS_SHAPE="wide"` sets the `shape` option as before.

```{note}
`Settings(ts_shape="long")` and the other `ts_*` settings, `settings.ts_shape`, and a
`settings={"ts_shape": "long"}` dict were the old way to set what are options now. They are gone, and
`Settings` refuses them with an error that names the option to pass instead:
`options=Options(shape="long")` (or `options={"shape": "long"}`) on the request. The `WD_TS_*`
variables stay and are read by `Options` alone.
```

## Settings

`Settings` have four layers from which to be sourced:

- Settings arguments e.g. Settings(cache_disable=True)
- environment variables e.g. `WD_CACHE_DISABLE="true"`
- local .env file in the same folder (same as above)
- default arguments set by `wetterdienst`

The arguments are overruled in the above order meaning:

- Settings argument overrules environmental variable
- environment variable overrules .env file
- .env file overrules default argument

As from the environment, only the `WD_` variables that name a setting are read from `.env`. Its
other keys, such as another program's, or a `WD_` key that names no setting, such as the misspelt
`WD_CACHE_DIABLE`, are ignored. A key within a setting, such as `WD_AUTH__KNMI_EDR`, is read as part of
that setting. A keyword to `Settings(...)` that names no setting is refused, the removed `ts_*` settings apart.

The following settings are available:

| name                 | description                                                           | default                            |
|----------------------|-----------------------------------------------------------------------|------------------------------------|
| cache_disable        | switch off caching                                                    | False                              |
| cache_dir            | set the directory where the cache is stored; where no home directory resolves, the default is a temporary directory per process, removed at exit; a directory that cannot be written is replaced the same way, with one warning (a full disk is not a directory that cannot be written: see [Cache size](#cache-size)) | platform specific / "wetterdienst" |
| fsspec_client_kwargs | pass arguments to fsspec, especially for querying data behind a proxy | User-Agent header, timeout 30      |
| use_certifi          | use certifi certificate bundle instead of system certificates         | False                              |
| cache_max_bytes      | the most the downloaded files in the cache directory may take together: over it the files used least recently go first, down to about 90 %, and are fetched again when they are needed. A number or a size such as `5GiB` or `500MB`; 0 for no limit. See [Cache size](#cache-size) | 0 (the official Docker image: 5 GiB) |
| max_download_bytes   | the most a single download may be, counted as the bytes arrive after a `Content-Encoding` is undone: a larger one, or a small one that inflates past it, is a `DownloadError` (REST 502) and nothing of it stays in the cache. A number or a size such as `512MiB` or `1GB`. See [Large files](#large-files) | 256 MiB |
| fetch_ahead          | the stations after the one a read is at whose files are fetched into the cache while it is parsed, for `dwd/observation`, `dwd/derived`, `chmi`, `hungaromet`, `imgw/meteorology` and `smhi`, at most 8: up to that many more connections to the host beside those of the station in hand, and no more than 8 per host for all the reads of a process together (the downloads of the stations in hand are not counted). 0 fetches one station after the other; the cache must be on, and `interpolate` and `summarize` do not fetch ahead. A missing or failed file is asked for twice, ahead and at its turn, and an outage can show up later, by up to twice the client timeout | 4 |
| auth                 | credentials of the providers that need them, each from its own variable, `WD_AUTH__AEMET`, `WD_AUTH__KNMI_EDR` (the key of KNMI's EDR API, not of its Open Data API, which is refused), `WD_AUTH__METNO_FROST` or `WD_AUTH__CEDA`; held as secrets and not printed (see the provider pages) | none |
| restapi_max_stations | the most stations one `values` or `history` request of the REST API and the MCP tools may read, counted per station and, with a window, only those that can have data in it (for `interpolate` and `summarize`, the most with a record in the window within the radius of the request), else a 400; 0 for no limit, see [Limits](restapi/limits.md) | 100 |
| restapi_max_rows     | the most rows (estimated) of an answer the REST API sends as one body, and the most rows a `filter` or `first` holds, else a 400; 0 for no limit. A row is about 1 KB of memory while the answer is built, see [Sizing a server](../web-app/run-your-own.md#sizing-the-backend) | 500000 |
| restapi_max_rows_in_flight | the most rows (estimated) that the answers being built hold together, over every request: a request that would pass it waits for the others, else a 503 with `Retry-After`; one of more rows than this is served alone; 0 for no budget, see [Rows in flight](restapi/running.md#rows-in-flight) | 500000 |
| restapi_max_stream_rows | the most rows (estimated) of a streamed answer (`format=ndjson`, `format=csv`), and of what a `filter` or `first` reads where it is the larger of this and `restapi_max_rows`, else a 400; 0 for no limit | 10000000 |
| restapi_max_groups   | the most groups of an answer of `statistics`, held as the stations are read, else a 400; 0 for no limit, see [Statistics](restapi/statistics.md) | 50000 |
| restapi_timeout      | seconds a REST API request may take until its answer begins (a stream: between two chunks), else a 504; 0 for none, see [Timeout](restapi/limits.md#timeout) | 60 |
| restapi_stall_timeout | seconds a client of a streamed REST API answer (`format=ndjson`, `format=csv`), or of another of more than 256 KiB, may take nothing of it before its connection is cut, which gives back the request's place and rows; 0 for never, see [A client that stops reading](restapi/limits.md#a-client-that-stops-reading) | 600 |
| restapi_max_concurrent | the most requests under `/api` the server works on at once, counted until their work is done and their answer is sent, else a 503 with `Retry-After`; 0 for no limit, see [Concurrency](restapi/running.md#concurrency) | 20 |
| restapi_allowed_hosts | comma-separated `Host` names the REST API and the MCP endpoint answer to, else a 400; empty for any. `wetterdienst restapi` on a loopback `--listen` sets the loopback names for its process, see [Allowed hosts](restapi/running.md#allowed-hosts) | none |
| restapi_plotting     | whether the REST API answers the chart formats (`html`, `png`, `jpg`, `svg`, `pdf`) of `stations`, `values`, `interpolate` and `summarize`; off, such a request is a 403 `charts-disabled` before anything is read. A chart is drawn in the server's process by vl-convert, one after another (about 11 s and 1.3 GB for a chart of 100,000 points, while `/health` was still answered, see [Charts](restapi/charts.md)); the library, the command line and the MCP tools are not affected, see [Charts](restapi/charts.md) | False |
| restapi_metrics_listen | the `host:port` the REST API serves its [usage metrics](metrics.md) at, on a port of their own; unset, nothing is counted. Needs the `metrics` extra, which the Docker image has; from 0.210.0 | none |

### Python

You can import and show Settings like

```{code-cell}
---
mystnb:
  number_source_lines: true
---
from wetterdienst import Settings

settings = Settings()
settings
```

or modify them for your very own request like

```{code-cell}
---
mystnb:
  number_source_lines: true
---
from wetterdienst import Settings

settings = Settings(cache_disable=True)
settings
```

and hand them to a request with `settings=`, next to the `options=` described [below](#options).

If your system is running behind a proxy e.g., like
[here](https://github.com/earthobservations/wetterdienst/issues/524)
you may want to use the `trust_env` setting like

```{code-cell}
---
mystnb:
  number_source_lines: true
---
from wetterdienst import Settings

settings = Settings(fsspec_client_kwargs={"trust_env": True})
settings
```

to allow requesting through a proxy.

A dict given as `fsspec_client_kwargs`, as an argument or as `WD_FSSPEC_CLIENT_KWARGS`, is merged
into the defaults rather than replacing them: the example above keeps the User-Agent header and the
timeout of 30. A key you give wins over the default of the same name, and `headers`, given as a
dict, is merged the same way, so a header of your own is sent alongside the User-Agent, and a
`User-Agent` of your own (in any capitalisation) replaces it. Give `"timeout": None` (`null` in
the environment variable) to use aiohttp's own default instead: five minutes for the whole request,
30 seconds to connect. A dict assigned to `fsspec_client_kwargs` on a `Settings` object that
already exists is merged the same way.

A number given as `timeout` in `fsspec_client_kwargs` (30 by default) is how many seconds a request
may wait before it fails: for a connection (including a free one from the pool), for the first byte
of the answer, or between two bytes of it. It does not limit the request as a whole, so a download
that keeps arriving is not cut off for being slow. A download as a whole is held to
`max_download_bytes` (256 MiB) and one hour, whatever the timeout, and fails with a `DownloadError` past either.
Eaufrance Hub'Eau ignores whatever `timeout` is given and uses 120 seconds, as its service can take longer than 30
seconds to answer.

### Large files

The default of 256 MiB is 1.6 times the largest file an ordinary request downloads. Raise it with
`WD_MAX_DOWNLOAD_BYTES` (or `Settings(max_download_bytes=...)`) if a provider's file is refused; the message names the
size it was held to. Three kinds of files are larger and keep a ceiling of their own, which the setting can raise but not
lower: the hourly record of one NOAA GHCN station (3 GiB), a month of DWD RADOLAN grids (2 GiB) and the readings of
one `ea/hydrology` measure (1 GiB). The setting is kept for the cache directory
(see `wetterdienst.util.limits`), and the page of a directory, the answer of a post and the KML runs of `dwd/mosmix` and
`dwd/dmo` are held to the default whatever it says.

### Cache size

`WD_CACHE_MAX_BYTES` (or `Settings(cache_max_bytes=...)`) holds the downloaded files of the cache directory to a size. It
is 0, no limit, for the library and the command line, as it was; the official Docker image sets 5 GiB (see
[Run your own](../web-app/run-your-own.md#what-the-cache-needs-on-disk)). What counts are the files under
`<cache_dir>/fsspec`: the downloaded files, the date kept beside each, the metadata file and the files of downloads that
are under way. The database of directory listings (`<cache_dir>/<expiry>/`, a few megabytes) is not counted.

The limit belongs to the cache directory, and every `Settings` that names it shares it (as `max_download_bytes` is
shared). A value in the environment is registered by every `Settings` that reads it, but an argument beats it: in the
image, `Settings(cache_max_bytes=0)` in a script holds for that directory, however many plain `Settings()` are built
after it (the library builds its own to read the cache directory), as does an assignment, `settings.cache_max_bytes = 0`.
The last argument or assignment for the directory decides.

Over the limit, the files **used least recently** go first, until what is left is about 90 % of it. A file is used when
it is downloaded and when it is read from the cache, so a file that never expires and is read every day stays, however
long ago it was downloaded. A file that was used within about the last 5 minutes is never taken, nor the metadata file, nor a
download under way (the use of a file is noted once a minute); a file that another process or thread has open is read to its end (on Windows, where a file that is
open cannot be removed, it is left). A reader that finds a file gone the moment it wants it downloads it again once,
so that it is no 404 (that download can fail as any other can).

There is no background thread: the download that finds a pass due makes it, which costs it 0.1 second to look at a cache
of 10,000 files and 0.3 second to remove a tenth of them. The rows of the files taken are dropped 2,000 files at a time in one rewrite of the metadata file (about 0.4 second at
100,000 files, more on a slow disk), the files are removed 500 at a time, and the lock of the directory is let go, with
a pause of 10 milliseconds, before each of these holds, so that another download waits for one of them and is served; a
pass works for 1 second, and finishes the 2,000 files it has begun. A directory that another process holds, or whose
metadata file cannot be changed, is left out and the files of the others are taken instead. A cache far over its limit (an old volume of
100,000 files that never had one) is emptied by several passes, each asked for by the one before, and no request waits
for all of it. A pass is due when a process asks for the cache directory for the first time (so a limit that was lowered
takes effect at the next start), after it has downloaded a tenth of the limit (at least 8 MiB, and at most one pass in
10 seconds) since the last pass, when a write failed for want of room, when the last pass left files to do (its second
ran out, or another process held the directory), and every hour. The hourly pass is made by a request: a server
that stays idle stays over its limit until the next one. So the cache can pass its limit by about a tenth of it, what
other processes add in the meantime, and what was used within 5 minutes at the last pass, which stays until the next
pass, an hour at the most. A file that is larger than the limit is kept for those 5 minutes and then goes with the next
pass, and each use of it after that downloads it again; the log says so once an hour. Several processes may share a
cache directory; a pass takes one directory at a time and leaves one that another process is working in to the next
pass.

What the files take is counted as the disk has it, in whole blocks, and never less than their length (the growth that
makes a pass due too): 40,000 files of 3 kB, each with its date beside it, are 346 MB there and 140 MB by their length.
Where the platform does not tell the blocks (Windows), or says 0 (some network and FUSE mounts), the length is counted.

A cache directory whose disk is full does not fail a request: the library answers from the source without keeping the
file, says so once an hour in the log, and tries again after a minute; a process that starts on a full disk first
removes what the limit lets go where a limit is set, and reads without the cache where none is (it does not move to a
temporary directory for good). The leftovers of downloads that were killed, more than an hour old, count and go like a
file. The directory listings are the same (one line an hour in the log, and the listing is asked of the source for a
minute), and `GET /ready` says `cache-full` and stays ready, see [Health and
readiness](restapi/server.md#health-and-readiness).

The database of directory listings is SQLite, which needs file locks. Where another process holds it locked for more
than a minute, the listings are asked of the source and the database is tried again every minute; the files stay cached
where they are. On a file system where locking never works (some network shares) that is for good: the cache then keeps
files but no listings. This is logged once.

If you're experiencing SSL certificate verification issues, especially in corporate environments or
when system certificates are outdated, you can enable the certifi certificate bundle:

```{code-cell}
---
mystnb:
  number_source_lines: true
---
from wetterdienst import Settings

settings = Settings(use_certifi=True)
settings
```

This uses the [certifi](https://pypi.org/project/certifi/) package which provides Mozilla's
carefully curated collection of Root Certificates for validating the trustworthiness of SSL
certificates while verifying the identity of TLS hosts.

### Files that cannot be read

A file of the cache that a provider cannot make into a table (a body that was cut, an outage page the provider answered
with a 200, a file that is not what its name says) would be served, and fail the same way, for as long as its directory
keeps it: 12 hours for a catalogue, a week for the largest files, for good for the files that never expire. So it is
dropped when the read fails on it, and the next request asks the provider again.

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
  body that arrived and is none drops the copy itself (the NOAA hourly inventory does).
- **No loop.** A file is dropped at most once in five minutes. One that fails again right after it was fetched anew is a
  reader that cannot read a good file, or a provider that sends a bad one for a while: it stays, fails at no cost to the
  provider, and is dropped once the five minutes are over.
- **The cache limit.** The blob, the date kept beside it and the row of the metadata file go, so the bytes the limit
  counts fall by what the file took; nothing is counted apart from the files that are there.
- **Cache off.** Nothing changes: with `cache_disable` or `NO_CACHE` no copy is held and none is dropped.

This is done where the core makes a provider's files into a frame (the list of stations, the values of a station, its
history), so every provider is covered, and for `dwd/alerts`, `dwd/storm_cells`, the NOAA hourly inventory, the series
of `smhi/observation` that it skips when they do not parse, and a body refused for being compressed while its name
does not say so. It is not done for `dwd/radar` (the file is handed to the caller's decoder), the KML runs of
`dwd/mosmix` and `dwd/dmo` (opened through the filesystem, not `download_file`), and the readers that carry on without a
file they cannot parse and name it to no one (`imgw/meteorology` codes, `geosphere`, `noaa/ghcn` timestamps,
`dwd/pollen`, `dwd/uvi`): the copy stays until it expires.

## Options

`Options` have the same four layers, and the arguments overrule the rest in the same order:

- Options arguments e.g. `Options(shape="long")`, or a dict of them, `options={"shape": "long"}`
- environment variables e.g. `WD_TS_SHAPE="wide"`
- local .env file in the same folder (same as above)
- default arguments set by `wetterdienst`

A dict names only the options it changes and leaves the rest to the environment and the defaults.
What it names replaces the environment's value for that option as a whole: a `unit_targets` dict
is not merged with a `WD_TS_UNIT_TARGETS` the host sets. `Options(...)` itself, as `Settings(...)`
does, merges a mapping it is given with the environment's key by key; give a dict, or use
`options.replace(...)`, to replace it. A key within an option, such as
`WD_TS_UNIT_TARGETS__TEMPERATURE`, is read as part of that option, and a keyword to `Options(...)`
that names no option is refused. As for the settings, only the `WD_TS_` variables that name an
option are read from `.env`.

An `Options` is frozen. `options.replace(shape="wide")` gives a changed copy, validated as a new
instance is. A request takes its options when it is built, so build it with the ones you want.

The environment variable of an option is its name in capitals behind `WD_TS_`, e.g.
`WD_TS_GEO_STATION_DISTANCE_HOMOGENEOUS`. The following options are available:

| name | description | default |
|------|-------------|---------|
| humanize | rename parameters to more meaningful names | True |
| shape | reshape the returned data to a [long/tidy format](https://vita.had.co.nz/papers/tidy-data.pdf), one of "long", "wide"; a wide row is one timestamp of one resolution, so resolutions get their own rows while datasets recorded at the same resolution share one, with their parameter names prefixed by the dataset name and the `dataset` column of that shared row left null | "long" |
| convert_units | convert values to target units | True |
| unit_targets | dictionary of overwrite target units e.g. `{"temperature": "degree_fahrenheit", "fraction": "decimal"}` | {} |
| skip_empty | skip a station whose requested parameters are covered too sparsely to be worth returning, where too sparsely is defined via `skip_threshold` and `skip_criteria`. The coverage of a parameter is the share of the readings the requested window can hold at its resolution that the station actually delivered; a request naming no window is measured against the span of the station's own series instead, read with the empty readings in it (and, for a resolution with no fixed interval such as `subdaily`, the share of the readings that carry a value), so `drop_nulls` does not change which stations are skipped. `dwd/mosmix` gives some elements at some steps only (`TX`, `TN`, `TM`, MOSMIX-SNOW's `snow_depth`), and which differs by station, so there a station is measured against its own rhythm and not against every hour: a step without a value counts against it only where it is at an hour of the day the station gives the element at (of the snow elements of MOSMIX-SNOW, at an hour divisible by three). Only real holes count: `TX` at 06 and 18 UTC, or at 18 UTC alone, is complete when every one of those steps is there, and steps past the forecast's horizon in the window do not count against a station. An element with no such step in the window has no say in the share beside the others (a station with nothing in the window is skipped). An element a station never gives (`DRR1` at the Zugspitze) is zero coverage, and `skip_empty` (with `skip_criteria` `min`) drops that station, see [the elements](../data/provider/dwd/mosmix/elements/index.md) | False |
| skip_threshold | use with `skip_empty` to define when a station is empty, with 1.0 meaning no values per parameter should be missing and e.g. 0.9 meaning 10 per cent of values can be missing; above 0 and at most 1 | 0.95 |
| skip_criteria | statistical criteria on which the percentage of actual values is calculated with options "min", "mean", "max", where "min" means the percentage of the lowest available parameter is taken, while "mean" takes the average percentage of all parameters and "max" does so for the parameter with the most percentage | "min" |
| drop_nulls | drop all empty entries thus reducing the workload, requires `shape="long"`: the wide shape keeps them but leaves this option as given, and `options.drop_nulls_effective` tells whether they are dropped | True |
| station_window_end_buffer | how many days after the end its catalogue publishes a station is still kept for the window of a request, the same for every resolution: `0` compares the end exactly, `7` keeps a station that ended up to a week before the window; `None` is the buffer by resolution (two days up to daily, 62 for monthly, 732 for annual), as the end a source publishes lags a station that is still reporting. The start is compared exactly. Read where stations are chosen by `filter_by_name` and in the `stations` listing of the command line, the REST API and MCP, not by the count of the limit or the walk of `values` for `all`, a box, a distance or a region, which have a fixed lag of 366 days (732 for annual); but for a `name`, where `filter_by_name` reads it; 0 to 3660 | None |
| plausibility | the mode of each plausibility check, `{"range": "soft", "stuck": "hard"}`: `hard` nulls a value the check finds implausible and keeps the number as `rejected:<check>,raw:<number>` in `quality_flags`, `soft` keeps it and flags it `suspect:<check>`. The checks are `range`, `elevation`, `stuck`, `consistency`, `floor`, `limits`, `source` (the source's own quality flag, soft by default), `step` (a jump between consecutive readings, soft by default) and `relations` (two readings of one file that contradict each other, soft by default); one not named keeps its mode, and `WD_TS_PLAUSIBILITY__RANGE=soft` sets one for a host. A bare mode sets every check, `plausibility="soft"` or `WD_TS_PLAUSIBILITY=soft`, and a check named beside it wins. A forecast network (`kind` `forecast`: `dwd/mosmix`, `dwd/dmo`, `dwd/swsmos`, `dwd/pollen`, `dwd/uvi`) is judged soft in every check but `floor` and `limits`, whatever is set here: it is flagged `suspect:<check>` and never nulled. The codes a source documents (`-999`, a calm, a trace) are no check. Interpolation and summary leave out a suspect value in any mode, and `skip_empty` counts the unflagged values alone. See [plausibility checks](../data/plausibility.md) | `{"range": "hard", "elevation": "hard", "stuck": "soft", "consistency": "hard", "floor": "hard", "limits": "hard", "source": "soft", "step": "soft", "relations": "soft"}` |
| limits | bounds of your own per parameter, `{"temperature_air_mean_2m": (-30, 45), "precipitation_amount": (None, 200)}`, which the plausibility check `limits` judges beside the physical `range`: a value outside is null with `rejected:limits,raw:<number>` (`plausibility["limits"]` is `hard`), or kept and flagged `suspect:limits` (`soft`; a forecast network follows the mode too). A key is a canonical parameter name (every dataset that serves it) or `resolution/dataset/parameter` (that dataset only, which wins where both name a parameter); an unknown name is an error. A bound is in the unit the values come back in (`unit_targets`, or the source's with `convert_units` off), either may be `None` but not both, `low` may not exceed `high`, and NaN and infinity are refused. `WD_TS_LIMITS` is a JSON object of `[low, high]` pairs (`{"temperature_air_mean_2m": [-30, 45]}`), and `WD_TS_LIMITS__TEMPERATURE_AIR_MEAN_2M='[-30, 45]'` sets one name. See [plausibility checks](../data/plausibility.md#bounds-of-your-own-limits) | {} |
| geo_station_distance_homogeneous | maximum distance (in km) to a station used for interpolation of a homogeneous parameter, one that varies slowly across a region such as air temperature or air pressure | 40.0 |
| geo_station_distance_heterogeneous | the same for a heterogeneous parameter, one that decorrelates within a few tens of kilometres such as precipitation, fresh snow or visibility | 20.0 |
| geo_station_distance | dictionary of per-parameter overrides of the two distances above, e.g. `{"precipitation_amount": 25.0}`, keyed by canonical parameter name. Used exactly as given, at every resolution, while the two distances above are the radius at hourly resolution | {} |
| geo_station_distance_resolution_factors | dictionary of factors the heterogeneous distance is multiplied by, keyed by resolution, e.g. `{"10_minutes": 1.0}` to search the full hourly radius at ten minutes. Resolutions left out keep their default factor: 0.75 for the minute resolutions, 1.0 hourly, 1.5 for `6_hours` and `subdaily`, 2.0 from daily upwards, where terrain rather than correlation is what bounds the search | {} |
| geo_use_nearby_station_distance | distance to the nearest station which decides whether the data is used directly from this station or if data is being interpolated | 1 |
| geo_min_gain_of_value_pairs | minimum gain of value pairs which decides whether to stop looking for further stations | 0.1 |
| geo_num_additional_stations | number of additional stations to take into account besides gain of value pairs | 3 |

For more on units see the chapter [Units](units.md), and for the two search radii and their
per-parameter overrides the chapter [Interpolation & Summary](interpolation.md#the-search-radius).

### Options in Python

You can import and show the options like

```{code-cell}
---
mystnb:
  number_source_lines: true
---
from wetterdienst import Options

options = Options()
options
```

or change them for your very own request like

```{code-cell}
---
mystnb:
  number_source_lines: true
---
from wetterdienst import Options

options = Options(shape="wide")
options.replace(humanize=False)
```

`options.tidy` tells whether the shape is long, and `options.drop_nulls_effective` whether the empty
entries are dropped, which they are in the long shape alone.
