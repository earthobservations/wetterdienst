## wetterdienst.core.station_search

*module*

Find one WMO number, WIGOS identifier or ICAO code at every provider that has it (GH-4075).

`find_stations_by_id` asks the networks whose metadata declares the id columns their station list fills
(`MetadataModel.station_id_list`) for the stations that carry an id, all at once, and answers one row per station.
Nothing is narrowed by region: a station can be listed by a provider far from where it stands, and only the lists say.

The ids are taken as equivalent where the standards say they are:

- the WIGOS identifier ``0-20000-0-N`` of WMO's own issuer and the WMO number ``N`` are one id, so a search for either
  finds a station that has the other;
- an ICAO code is searched, and so are the WMO numbers of the stations it finds: ``EDDH`` finds Hamburg's station at
  every provider whose list has the aerodrome's code, and then those that list its WMO number, which most do not
  write the ICAO code beside.

`provider` and `network` narrow the answer to the declared networks that match (GH-4319): `provider="dwd"` reads DWD's
five lists and answers their rows, which is faster. They say whose rows are answered, not how an id is resolved: an ICAO
code is turned into WMO numbers through every list that holds ICAO codes, so `icao_id="EDDH", provider="dwd",
network="observation"` finds DWD's station `01975` as the search without a filter does. A provider or network that
names none that declares a list is an `ApiNotFoundError` that lists the ones that do, raised before anything is read.

A row says which of its ids matched (``matched_by``) and whether the id searched for was the station's own
(``direct``) or came by an equivalence (``equivalent``). The lists are one for each network, named in the row
(``resolution`` and ``dataset``): another dataset of a network may list stations this one does not.

A network that fails is a warning that names it and the others answer; if every network that was asked fails the
search raises an `UpstreamError` that names them, since an outage is no answer of no station. One that needs
credentials the settings do not hold is a warning too, and is not counted as asked. A network that answers 429 is a
warning as well (`network-rate-limited`: it names the network and the wait the provider asks for) and the others
answer: the search asks eighteen providers, and one that limits this installation must not take the other seventeen
down (GH-4303). Only if every network that was asked failed or was rate-limited is it an error, and with one 429 among
them it is the `ProviderRateLimitError` (the longest wait of them), not the `UpstreamError`, since the same search can
succeed once the limit resets. A single request of one provider keeps the rule: a 429 is never swallowed.

The rule holds for the lists that can answer the question as well (GH-4598): a search for ICAO codes alone (no WMO
number or WIGOS identifier) can be answered by a list that holds ICAO codes and by none other, so if every one of those
that was asked failed or was rate-limited it raises the same errors, whatever the other networks answered, with or
without a `provider` or `network`: with no list that holds them read, the search knows nothing of the code and an empty
answer would say that no station has it. With a WMO number or WIGOS identifier among the ids the other networks can
answer, and the lists that failed are warnings.

The hits of a network whose list names stations that have no data (`noaa/ghcn`, read without its inventory) are
checked one by one for the file of the station, and a station with none is no row. A check that cannot be made, a 429
included, keeps the row and is a warning.

### wetterdienst.core.station_search.SearchedNetwork

*class*

A network the search asked, the list it read and what came of it.

#### wetterdienst.core.station_search.SearchedNetwork.provider

```python
provider: str
```

#### wetterdienst.core.station_search.SearchedNetwork.network

```python
network: str
```

#### wetterdienst.core.station_search.SearchedNetwork.resolution

```python
resolution: str | None
```

#### wetterdienst.core.station_search.SearchedNetwork.dataset

```python
dataset: str | None
```

#### wetterdienst.core.station_search.SearchedNetwork.ids

```python
ids: tuple[str, ...]
```

#### wetterdienst.core.station_search.SearchedNetwork.status

```python
status: Status
```

#### wetterdienst.core.station_search.SearchedNetwork.stations_with_ids

```python
stations_with_ids: int | None = None
```

#### wetterdienst.core.station_search.SearchedNetwork.message

```python
message: str | None = None
```

#### wetterdienst.core.station_search.SearchedNetwork.__init__

```python
__init__(
    self,
    provider: str,
    network: str,
    resolution: str | None,
    dataset: str | None,
    ids: tuple[str, ...],
    status: Status,
    stations_with_ids: int | None = None,
    message: str | None = None
) -> None
```

### wetterdienst.core.station_search.StationIdSearchResult

*class*

The answer of `find_stations_by_id`: the stations, and what was asked and how it went.

`df` has one row per station and network (`COLUMNS`), sorted by provider, network and station id. `searched` names
each network that was asked, whether it answered, failed, was rate-limited or was not configured.

#### wetterdienst.core.station_search.StationIdSearchResult.request

```python
request: dict[str, list[str]]
```

#### wetterdienst.core.station_search.StationIdSearchResult.also_searched

```python
also_searched: dict[str, list[str]]
```

#### wetterdienst.core.station_search.StationIdSearchResult.df

```python
df: pl.DataFrame
```

#### wetterdienst.core.station_search.StationIdSearchResult.searched

```python
searched: list[SearchedNetwork]
```

#### wetterdienst.core.station_search.StationIdSearchResult.warnings

```python
warnings: list[ResponseWarning] = field(default_factory=list)
```

#### wetterdienst.core.station_search.StationIdSearchResult.matched

```python
matched: int | None = None
```

#### wetterdienst.core.station_search.StationIdSearchResult.provider

```python
provider: str | None = None
```

#### wetterdienst.core.station_search.StationIdSearchResult.network

```python
network: str | None = None
```

#### wetterdienst.core.station_search.StationIdSearchResult.to_dict

```python
to_dict(self) -> list[dict[str, object]]
```

Give the stations as a list of dictionaries, one for each row of `df`.

#### wetterdienst.core.station_search.StationIdSearchResult.to_compact

```python
to_compact(self) -> str
```

Write the answer as compact text: a header, the stations, their providers and the networks asked (GH-4622).

The header says what was asked (the ids and filters as read, the ids searched besides), the counts, what
wetterdienst did to the data and the warnings; the tables are the stations (a row for each station and network,
with `provider` and `network` first), the providers that have one with their licences and credit lines, and
`searched`, every network that was asked and what came of it. It holds every field of `to_dict()` and of the
`metadata` block of the REST answer, but for `retrieved_at` (to the minute) and the producer's `repository`
and `documentation`, which the header words more shortly. The grammar is in `docs/usage/compact.md`. Warnings
are those of the search and those recorded since the request began, as for the REST answer.

**Returns**

| type | description |
| --- | --- |
| str | The text, UTF-8, ending with a line `# end rows=N`, N the stations. |

#### wetterdienst.core.station_search.StationIdSearchResult.__init__

```python
__init__(
    self,
    request: dict[str, list[str]],
    also_searched: dict[str, list[str]],
    df: pl.DataFrame,
    searched: list[SearchedNetwork],
    warnings: list[ResponseWarning] = list(),
    matched: int | None = None,
    provider: str | None = None,
    network: str | None = None
) -> None
```

### wetterdienst.core.station_search.find_stations_by_id

```python
find_stations_by_id(
    wmo_id: str | int | Sequence[str | int] | None = None,
    wigos_id: str | Sequence[str] | None = None,
    icao_id: str | Sequence[str] | None = None,
    provider: str | None = None,
    network: str | None = None,
    settings: Settings | None = None
) -> StationIdSearchResult
```

Find the stations that carry a WMO number, WIGOS identifier or ICAO code, at every provider that lists them.

Asks every network that declares the id columns its station list fills (`MetadataModel.station_id_list`), all at
once and whatever the region, and answers one row for
each station that has one of the ids searched for, or an equivalent one. A WMO number sits on one station of most
providers and on up to four of `noaa/ghcn`, so the
answer is a list, and a station that two providers list is a row of each.

The list of a network is the one it declares, named in each row by `resolution` and `dataset`: the other datasets
of the network may list stations it does not. A cold search downloads the lists, about 30 MB, in about 9 s on a
good connection and longer on a slow one; the cache of the library holds each list, so the same search again, or
one for another id, takes about a second. The hits of `noaa/ghcn`, whose list is read without the inventory and so
names stations that have no data, are checked for the data file of the station (one download each, held in the
cache for a read of the values), and a station with none is no row.

**Parameters**

| name | type | description |
| --- | --- | --- |
| `wmo_id` | str \| int \| Sequence[str \| int] \| None | One WMO number or several, as text or as numbers. One to five digits are read as the number with its leading zeros: ``1001`` is ``01001``. |
| `wigos_id` | str \| Sequence[str] \| None | One WIGOS station identifier or several, ``<series>-<issuer>-<issue number>-<local id>``. One of WMO's own issuer, ``0-20000-0-10381``, is the WMO number ``10381`` as well. |
| `icao_id` | str \| Sequence[str] \| None | One ICAO code or several, in any case. The WMO numbers of the stations it finds are searched too. |
| `provider` | str \| None | Answer only the networks of this provider, e.g. ``"dwd"``; only their lists are read, besides those that hold ICAO codes where an `icao_id` is searched. Left out, every provider. |
| `network` | str \| None | Answer only the networks of this name, e.g. ``"observation"``: of the `provider` where one is given, else of every provider that has a network of that name. Both given, the network of that provider. Left out, every network. |
| `settings` | [`Settings`](#wetterdienstsettingssettings) \| None | The settings of the host, which the networks read their cache directory, network client and credentials from; the process-wide ones where left out. |

**Returns**

| type | description |
| --- | --- |
| [`StationIdSearchResult`](#wetterdienstcorestation_searchstationidsearchresult) | The stations (`df`, with `matched_by` and `match`), the networks that were asked and the warnings. |

**Raises**

| type | description |
| --- | --- |
| ValueError | no id is given, or one is not in the notation of its kind. |
| ApiNotFoundError | `provider` or `network` names no network that declares a station list for the search (an unknown provider or network, or one that publishes no ids with its stations); nothing is read. The message lists the networks that can be searched. |
| TypeError | an id is neither a text nor a number. |
| UpstreamError | every network that was asked failed, so that the search knows nothing: it names them. So does a search for `icao_id` alone (no `wmo_id` or `wigos_id`) in which every list that holds ICAO codes and was asked failed, whatever the other networks answered. A network that fails while others answer is a warning of the answer. |
| ProviderRateLimitError | every network that was asked failed or was rate-limited (a 429), and at least one was rate-limited: it carries the longest wait asked for; the same for the lists that hold ICAO codes of a search for `icao_id` alone. A network that answers 429 while others answer is a `network-rate-limited` warning of the answer. |
