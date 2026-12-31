# Find a station by WMO, WIGOS or ICAO id

One weather station often has more than one provider, each under an id of its own. Three ids name it the same way
everywhere, and a search by one of them finds the station across providers.

| Id | Example | Column |
| --- | --- | --- |
| WMO number | `10147` | `wmo_id` |
| WIGOS station identifier | `0-20000-0-10147` | `wigos_id` |
| ICAO code | `EDDH` | `icao_id` |

<details>
<summary>An example, and where the ids come from</summary>

Hamburg's airport is DWD's `01975` in the observations, `10147` in MOSMIX, `GM000010147` at NOAA GHCN and the
aerodrome `EDDH`.

The three ids are columns of every stations frame, where a provider publishes them. This page is about the question
across providers: *the station with WMO 10381, or ICAO EDDH, at every provider that has it*.

</details>

The search is one function in Python, one command, one [REST route](restapi/station-ids.md) and one MCP tool, which all
answer the same list.

```bash
wetterdienst station-ids --wmo-id=10381
http localhost:7890/api/v1/station-ids wmo_id==10381
```

```python
from wetterdienst.core.station_search import find_stations_by_id

result = find_stations_by_id(wmo_id="10381")
print(result.df)  # one row for each station
```

`provider` and `network` narrow the search to the networks they name ([Narrowing the search](#narrowing-the-search)).

## The answer

A list, one row for each station and network, sorted by provider, network and station id. No row means no listed
station has the id, which is an answer and no error.

| Column | Meaning |
| --- | --- |
| `provider`, `network` | where the station is listed, as a request names them |
| `resolution`, `dataset` | the station list that was read, see [The lists](#the-lists) |
| `station_id` | the provider's own id: pass it to `stations` or `values` |
| `name`, `latitude`, `longitude`, `elevation` | as the provider lists the station; null where it does not say |
| `wmo_id`, `wigos_id`, `icao_id` | as the provider publishes them with the station, else null |
| `matched_by` | which of the station's ids matched: `wmo_id`, `wigos_id` or `icao_id` |
| `match` | `direct` where the id asked for is the one the station has, `equivalent` where an id equivalent to it is |

<details>
<summary>Repeated stations, and the metadata block</summary>

One WMO number can sit on several stations of one network (NOAA GHCN lists up to four). A station that one list repeats
is one row, told by its strongest match.

The REST API, the command line and the MCP tool wrap the rows in the `metadata` block of every answer, which for this
answer says:

- `request`: the ids as given, each in the notation of its column, and the `provider` and `network` filters (null where
  not given).
- `request.also_searched`: the ids that were searched besides because they are equivalent, see
  [The ids are equivalent](#the-ids-are-equivalent).
- `searched`: every network that was asked, with the list it read, the id columns that list fills, the number of
  stations of it that carry an id, and its `status`: `searched`, `failed`, `rate-limited` or `not-configured`.
- `providers`: the licence and the credit line of each provider that has a station in the answer, since the answer holds
  several providers' data (there is no one `provider` as in the answers of `stations`).
- `counts`, `warnings`, the versions, the time and the `processing_note`, as every block has them.
- `counts.stations` is the rows of the answer, and `counts.stations_matched` the stations the search found (the header
  `X-Wetterdienst-Stations-Matched` of a CSV has it). The second is more where an MCP tool's answer was cut (see
  [Failures](#failures)), and equal to the first otherwise.

</details>

## The ids are equivalent

A search by one id also finds stations that carry an equivalent one. `match` tells the two apart for each row, and
`also_searched` of the `metadata` block names the ids that were added.

- **WIGOS `0-20000-0-N` and WMO `N` are one id**, so a search for either finds a station that has the other.
- **An ICAO code also searches the WMO numbers of its hits.**

<details>
<summary>How the two rules read, with examples</summary>

**WIGOS and WMO.** WMO's own issuer, 20000, writes the WMO number as the local part of the WIGOS identifier.
`wigos_id=0-20000-0-10381` finds the stations whose `wmo_id` is `10381`, and `wmo_id=10381` finds one that has only the
identifier.

The leading zeros are read as the filters of the stations of one network read them: `1001` is `01001`,
`0-056-101-01002` is `0-56-101-01002`. A WIGOS identifier of a national issuer (`0-756-0-BIA`) is no WMO number, even
where its local part looks like one.

**ICAO.** `icao_id=EDDH` finds the stations that list the aerodrome by its code (DWD's MOSMIX, DMO and POI), and then
the stations that list its WMO number `10147` and no code: DWD's observations `01975` and NOAA GHCN `GM000010147`.

</details>

## The lists

Each network that publishes the ids declares **one station list** to look them up in, and all of them are asked at once,
whatever the region. A station can be listed by a provider far from where it stands, and only the lists say.

- **Other datasets of a network may hold more stations**, so the row names the list it comes from.
- **A network that needs a key** (`aemet`, `knmi`, `metno`) is asked only where the settings hold its credentials.
- **A `noaa/ghcn` station found to have no data file** is left out of the answer.

| Network | List read | Ids it fills |
| --- | --- | --- |
| `dwd/observation` | `daily/climate_summary` | `wmo_id`, `wigos_id` |
| `dwd/derived` | `daily/soil` (the datasets with DWD's station ids, not the grids) | `wmo_id`, `wigos_id` |
| `dwd/mosmix` | `hourly/small` | `wmo_id`, `icao_id` |
| `dwd/dmo` | `hourly/icon` | `wmo_id`, `icao_id` |
| `dwd/poi` | `hourly/data` | `wmo_id`, `icao_id` |
| `chmi/observation` | `daily/data` | `wmo_id`, `wigos_id` |
| `dmi/observation` | `daily/data` | `wmo_id`, `wigos_id` |
| `eccc/observation` | `daily/data` | `wmo_id` |
| `fmi/observation` | `hourly/data` | `wmo_id`, `wigos_id`, `icao_id` |
| `geosphere/observation` | `daily/data` | `wmo_id` |
| `meteofrance/synop` | `subdaily/data` | `wmo_id` |
| `meteoswiss/observation` | `daily/data` | `wmo_id`, `wigos_id` |
| `noaa/ghcn` | `daily/data` | `wmo_id` |
| `nws/observation` | `hourly/data` | `wmo_id` |
| `rmi/observation` | `10_minutes/data` | `wmo_id`, `wigos_id` |
| `aemet/observation` (key) | `daily/data` | `wmo_id` |
| `knmi/observation` (key) | `daily/data` | `wmo_id`, `wigos_id` |
| `metno/frost` (key) | `hourly/data` | `wmo_id`, `wigos_id` |

<details>
<summary>The declaration, other datasets and keys</summary>

A network declares its list in its metadata (`MetadataModel.station_id_list`: the resolution, the dataset and the id
columns that list fills). The tests hold the declaration to the station list of the network: the columns it names are
the ones the list fills.

A station that only reports hourly wind is not in `dwd/observation`'s `daily/climate_summary`. A search finds the
stations of the declared list, and `stations` of the dataset you want to read values from says whether a station is
there too.

Without credentials (`WD_AUTH__AEMET`, `WD_AUTH__KNMI_EDR`, `WD_AUTH__METNO_FROST`) a keyed network is named in a
`network-not-configured` warning, and it is never a failure.

</details>

<details>
<summary>How NOAA GHCN hits are checked for a data file</summary>

`noaa/ghcn` is read without `ghcnd-inventory.txt` and `ghcnh-inventory.txt`, which hold the elements (the daily one) or
the record span (the hourly one) of each station and no id (36 and 93 MB beside the 11 and 4 MB of the stations files).

The stations file also lists the 147 stations that the inventory has no line for, which `stations` leaves out, and 146
of them have no data file. So each GHCN hit is checked for the daily file the values are read from: NCEI's `by_station`
file, then the AWS mirror's.

The check is one download for each hit, held in the cache for a read of the values, at most eight for a search (there
is no cheaper request in the library). A station with no file is no row: WMO `10628` (Geisenheim, `GMM00010628`) is not
an answer.

A check that cannot be made (no connection, a 5xx) keeps the row and is a `station-file-unchecked` warning that names
the station. So is a 429 of the file's host, and the checks of that network that have not begun are then left unmade.

</details>

## Narrowing the search

Without a filter every network in the table of [The lists](#the-lists) is asked. `provider` and `network` are optional
filters of those networks, on the surfaces and in Python alike.

| Given | Asked |
| --- | --- |
| nothing | every network of the table |
| `provider=dwd` | that provider's networks in the table (DWD's observations, derived, MOSMIX, DMO and POI) |
| `provider=dwd`, `network=observation` | that one network |
| `network=observation` alone | the networks of that name at every provider (`observation` is the network of eleven) |

A filter says whose rows are answered, not how an id is resolved: an ICAO code is still looked up in every list that
holds ICAO codes.

<details>
<summary>How filters are spelled and read</summary>

The filters are `--provider` and `--network` on the command line, `provider` and `network` of the route and the MCP
tool, and the keyword arguments of `find_stations_by_id`.

`network` alone is a filter on the name, as `provider` alone is on the provider, and both together name one network. The
names are read as `providers` lists them, in any case and without blanks, and an empty one is no filter.

</details>

<details>
<summary>ICAO codes under a filter</summary>

An ICAO code is turned into the WMO numbers of the stations that list it, and those are searched in the lists. So a
search with an `icao_id` also reads every list that holds ICAO codes (`dwd/mosmix`, `dwd/dmo`, `dwd/poi`,
`fmi/observation`) whatever the filter, and then answers only the rows of the networks the filter names.

`icao_id=EDDH provider=dwd network=observation` finds the observation's station `01975` (`match` is `equivalent`), as
the search without a filter does, and `provider=noaa` finds `GM000010147`. An id that is in no list is still no row.

`metadata.searched` names every network that was read, those that only resolved the code included, and
`metadata.request` the `provider` and `network` as they were read (null where not given).

</details>

<details>
<summary>A provider or network that cannot be searched</summary>

A provider or network that names no network with a declared station list is refused before any list is read, as a
provider that does not exist is refused by the other routes:

- `ApiNotFoundError` in Python,
- a 404 `unknown-network` at REST and in the MCP tool,
- a usage error (exit 2) on the command line.

The message says which it is (no such provider, no such network, or a real one that publishes no ids with its stations,
such as `imgw` or the standalone `dwd/radar`) and lists the networks that can be searched.

</details>

## What it costs

The first search reads the station lists, about 30 MB, concurrently: about 9 s on a good connection, longer on a slow
one or when a provider is slow. The same search again, or one for another id, takes about a second.

<details>
<summary>Caching and filters</summary>

A `provider` reads only its own lists (besides those that hold ICAO codes where an `icao_id` is searched), so it is
quicker. The library's cache keeps each list: twelve hours for most, the directory listings of DWD a few minutes.

The MCP tool states the cold latency in its description so that a client does not repeat it.

</details>

## Failures

A network that cannot be read or is rate-limited is left out with a warning, and the others answer. **If every network
that was asked failed or was rate-limited, the search is an error, not an empty answer**, since an outage or a limit
must never read as no such station.

| Case | Warning, `status` in `searched` |
| --- | --- |
| list cannot be read, or network cannot be imported on the server | `network-failed`, `failed` |
| provider answers 429 | `network-rate-limited`, `rate-limited` |

<details>
<summary>What the two warnings say</summary>

A `network-failed` warning names the network and says why. A network that cannot be imported has a null `resolution` and
`dataset` in `searched`, as its declaration is not known. A failure that is a defect of the library is logged with its
traceback and told as an unexpected error, not by its text.

A `network-rate-limited` warning names the network and the wait the provider asks for (`retry after 30 s`, or that the
provider names none). One keyed provider that limits this installation (AEMET's quota is the usual one) must not take
the other seventeen networks down.

It is the one rule of the library that differs from a single request, where a 429 is never swallowed: a search asks many
providers, and an answer of the others says what it lacks.

A network that is merely not configured is not counted as asked.

</details>

<details>
<summary>Which error, when nothing could be read</summary>

| Among the failures | Python | REST | Command line |
| --- | --- | --- | --- |
| no 429 | `UpstreamError` | 502 | exit 1 |
| at least one 429 | `ProviderRateLimitError` | 503 with `Retry-After` | exit 1 |

Both errors name the networks. The `ProviderRateLimitError` also carries the longest wait asked for, since the same
search can succeed once the limit resets.

</details>

<details>
<summary>A search for an ICAO code alone</summary>

The same errors apply to a search for `icao_id` alone (no `wmo_id` or `wigos_id`), as only the lists that hold ICAO
codes (today DWD's MOSMIX, DMO and POI and FMI's observation) can answer it.

If every one of them that was asked failed or was rate-limited, it is an error, whatever the other networks answered and
with or without `provider` and `network`: they cannot resolve the code, and an empty list would read as no station
having it.

With a `wmo_id` or `wigos_id` among the ids the other networks answer, and the lists that failed are warnings.

</details>

<details>
<summary>An MCP answer that is cut</summary>

An MCP tool's answer is cut to 40,000 characters, as that of `stations` is, keeping the first rows, with an
`answer-truncated` warning that tells to ask for fewer ids. `counts.stations_matched` still says how many were found.

</details>

## The compact text

`format=compact` answers [a text of tables](compact.md#station-ids) that holds the same as the JSON in about half the
characters. The MCP tool answers it where a call gives no `format`, and `format=json` gives the JSON. The REST API, the
command line and Python keep `json` as their default.

<details>
<summary>How to ask for it, and what it holds</summary>

Ask with `--format=compact` on the command line, or `StationIdSearchResult.to_compact()` in Python. The networks that
found nothing are most of the JSON.

The compact text is:

- a header with the request, the counts, the processing note and every warning,
- the `stations` table (a row for each station and network, `provider`, `network`, `station_id` and the ids in every
  row),
- the `providers` and `licenses` tables,
- and `searched`.

</details>

## Python

`find_stations_by_id` takes at least one of `wmo_id`, `wigos_id` and `icao_id` (one id or several) and returns a
`StationIdSearchResult`.

| Argument | Meaning |
| --- | --- |
| `wmo_id`, `wigos_id`, `icao_id` | the ids to search for |
| `provider`, `network` | optional filters |
| `settings` | the settings of the host |

| Result | What it holds |
| --- | --- |
| `df` | the rows of [The answer](#the-answer) |
| `request` | the ids asked for |
| `also_searched` | the equivalent ids that were searched too |
| `searched` | a `SearchedNetwork` for each network asked |
| `warnings` | the warnings of the search |

`to_compact()` writes the result as [the compact text](compact.md#station-ids).

```{autodoc2-object} wetterdienst.core.station_search.find_stations_by_id
render_plugin = "myst"
no_index = true
```
