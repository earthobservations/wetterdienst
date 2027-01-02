# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Find one WMO number, WIGOS identifier or ICAO code at every provider that has it (GH-4075).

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
"""

from __future__ import annotations

import contextvars
import logging
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, ClassVar, Literal, ParamSpec, TypeVar, cast

import polars as pl

from wetterdienst.api import Wetterdienst
from wetterdienst.exceptions import (
    ApiNotFoundError,
    ConfigurationError,
    CredentialMissingError,
    ProviderRateLimitError,
    RequestError,
    UpstreamError,
)
from wetterdienst.metadata.renamed import REMOVED_NETWORKS, removed_network
from wetterdienst.model.station_ids import (
    search_icao_id,
    search_wigos_id,
    search_wmo_id,
    wmo_id_of_wigos_expr,
)
from wetterdienst.util.response_warnings import (
    ResponseWarning,
    begin_response,
    record_response_warning,
    recorded_warnings,
    warn_response,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence
    from concurrent.futures import Future

    from wetterdienst.model.metadata import StationIdColumn, StationIdList
    from wetterdienst.settings import Settings

log = logging.getLogger(__name__)

P = ParamSpec("P")
T = TypeVar("T")

#: how many networks are asked at once: more than the cores of a laptop help with, and fewer than the connections a
#: host that serves all of them (DWD answers five of the networks) takes kindly
MAX_WORKERS = 8

#: the code of the warning that names a network whose list could not be read, which the others answer without
NETWORK_FAILED = "network-failed"
#: the code of the warning that names a network that answered 429, which the others answer without (GH-4303)
NETWORK_RATE_LIMITED = "network-rate-limited"
#: the code of the warning that names a network that needs credentials the settings do not hold
NETWORK_NOT_CONFIGURED = "network-not-configured"
#: the code of the warning that names the stations of a hit list whose data file could not be checked, which stay in the
#: answer
STATION_FILE_UNCHECKED = "station-file-unchecked"

#: how many hits of one network are checked for a data file: a handful for an id (a WMO number sits on up to four
#: stations of `noaa/ghcn`), and an ICAO code or a list of ids no more than a few more. Hits beyond it stay unchecked
MAX_FILE_CHECKS = 8

WMO_ISSUER_PREFIX = "0-20000-0-"

#: the columns of the answer, in order
COLUMNS = [
    "provider",
    "network",
    "resolution",
    "dataset",
    "station_id",
    "name",
    "latitude",
    "longitude",
    "elevation",
    "wmo_id",
    "wigos_id",
    "icao_id",
    "matched_by",
    "match",
]

_ID_COLUMNS: tuple[StationIdColumn, ...] = ("wmo_id", "wigos_id", "icao_id")

Status = Literal["searched", "failed", "not-configured", "rate-limited"]


@dataclass(frozen=True)
class SearchedNetwork:
    """A network the search asked, the list it read and what came of it."""

    provider: str
    network: str
    #: the resolution and the dataset of the list the network declares for the search; null for a network that could not
    #: be imported, whose declaration is not known
    resolution: str | None
    dataset: str | None
    #: the id columns that list fills
    ids: tuple[str, ...]
    status: Status
    #: the stations of the list that carry at least one id; null for a network that was not read
    stations_with_ids: int | None = None
    #: why a network that was not read was not
    message: str | None = None


@dataclass(frozen=True, eq=False)
class StationIdSearchResult:
    """The answer of `find_stations_by_id`: the stations, and what was asked and how it went.

    `df` has one row per station and network (`COLUMNS`), sorted by provider, network and station id. `searched` names
    each network that was asked, whether it answered, failed, was rate-limited or was not configured.
    """

    #: the ids as given, each in the notation of its column
    request: dict[str, list[str]]
    #: the ids searched besides, by an equivalence: the WMO numbers of a WIGOS identifier of WMO's issuer and of the
    #: stations an ICAO code found, and the WIGOS identifiers of WMO's issuer of every WMO number searched
    also_searched: dict[str, list[str]]
    df: pl.DataFrame
    searched: list[SearchedNetwork]
    warnings: list[ResponseWarning] = field(default_factory=list, compare=False)
    #: how many stations were found where `df` holds fewer because a tool's answer was cut to its budget; None
    #: where nothing was cut, so that the rows of `df` are the count (`counts.stations_matched`, GH-4472)
    matched: int | None = None
    #: the filters the search was given (`provider`, `network`), lower case, None where not given (GH-4319)
    provider: str | None = None
    network: str | None = None

    #: it holds a frame and is mutable: unhashable
    __hash__: ClassVar[None] = None

    def __eq__(self, other: object) -> bool:
        """Compare with another search by what it holds, as the results do: not by its warnings (GH-5471)."""
        from wetterdienst.model.result import _equal_by_fields  # noqa: PLC0415

        return _equal_by_fields(self, other)

    def to_dict(self) -> list[dict[str, object]]:
        """Give the stations as a list of dictionaries, one for each row of `df`."""
        return self.df.to_dicts()

    def to_compact(self) -> str:
        """Write the answer as compact text: a header, the stations, their providers and the networks asked (GH-4622).

        The header says what was asked (the ids and filters as read, the ids searched besides), the counts, what
        wetterdienst did to the data and the warnings; the tables are the stations (a row for each station and network,
        with `provider` and `network` first), the providers that have one with their licences and credit lines, and
        `searched`, every network that was asked and what came of it. It holds every field of `to_dict()` and of the
        `metadata` block of the REST answer, but for `retrieved_at` (to the minute) and the producer's `repository`
        and `documentation`, which the header words more shortly. The grammar is in `docs/usage/compact.md`. Warnings
        are those of the search and those recorded since the request began, as for the REST answer.

        Returns:
            The text, UTF-8, ending with a line `# end rows=N`, N the stations.

        """
        from wetterdienst.ui.render import compact_station_ids  # noqa: PLC0415
        from wetterdienst.ui.response_metadata import station_ids_metadata  # noqa: PLC0415

        return compact_station_ids(self, station_ids_metadata(self))


def _declared_lists() -> tuple[list[tuple[str, str, StationIdList]], list[SearchedNetwork]]:
    """Give the networks that declare a list for the search (provider, network, the list) and those that cannot be read.

    A network whose module cannot be imported on this server (a dependency is missing) is a failed entry of `searched`:
    its declaration is not known, and it is neither asked nor left out unsaid.
    """
    declared: list[tuple[str, str, StationIdList]] = []
    failed: list[SearchedNetwork] = []
    for provider, networks in Wetterdienst.registry.items():
        for network in networks:
            if Wetterdienst.is_standalone(provider, network):
                continue
            try:
                metadata = Wetterdienst.resolve(provider, network).metadata
            except ImportError as e:
                # the text of an `ImportError` is the library's and may name a path of the server: the log has all of it
                log.warning(f"{provider}/{network} cannot be imported: {e}")
                missing = f": the module '{e.name}' is missing" if isinstance(e, ModuleNotFoundError) and e.name else ""
                failed.append(
                    SearchedNetwork(
                        provider,
                        network,
                        None,
                        None,
                        (),
                        "failed",
                        None,
                        f"it cannot be imported on this server{missing}",
                    )
                )
                continue
            if metadata.station_id_list is not None:
                declared.append((provider, network, metadata.station_id_list))
    return declared, failed


def _unlisted_message(
    provider: str | None,
    network: str | None,
    declared: list[tuple[str, str, StationIdList]],
    import_failures: list[SearchedNetwork],
) -> str:
    """Say why `provider` and `network` select no network of the search, and which networks it can be narrowed to."""
    registry = Wetterdienst.registry
    if provider is not None and (removed := removed_network(provider, network, has_networks=provider in registry)):
        what = removed
    elif provider is not None and provider not in registry:
        what = f"No API available for provider '{provider}'."
    elif provider is not None and network is not None and network not in registry[provider]:
        what = f"No API available for provider '{provider}' and network '{network}'."
    elif provider is None and network is not None and not any(network in networks for networks in registry.values()):
        gone = [removed_network(of, name) for of, name in REMOVED_NETWORKS if name == network]
        what = " ".join(filter(None, gone)) or f"No provider has a network '{network}'."
    else:
        named = "/".join(name for name in (provider, network) if name is not None)
        what = f"'{named}' does not list stations with a WMO, WIGOS or ICAO id."
    listed = ", ".join(
        sorted(
            [f"{p}/{n}" for p, n, _ in declared] + [f"{entry.provider}/{entry.network}" for entry in import_failures]
        )
    )
    return f"{what} The networks that can be searched by id are: {listed}."


def _narrowed(
    declared: list[tuple[str, str, StationIdList]],
    import_failures: list[SearchedNetwork],
    provider: str | None,
    network: str | None,
) -> tuple[list[tuple[str, str, StationIdList]], list[SearchedNetwork]]:
    """Keep the declared networks that `provider` and `network` name, both of them where both are given.

    Raises:
        ApiNotFoundError: they select no network that declares a list.

    """
    if provider is None and network is None:
        return declared, import_failures

    def wanted(name: tuple[str, str]) -> bool:
        return (provider is None or name[0] == provider) and (network is None or name[1] == network)

    kept = [entry for entry in declared if wanted(entry[:2])]
    failed = [entry for entry in import_failures if wanted((entry.provider, entry.network))]
    if not kept and not failed:
        raise ApiNotFoundError(_unlisted_message(provider, network, declared, import_failures))
    return kept, failed


def _reason_of(error: Exception, name: str) -> str:
    """Give why a network failed, for the answer: what an upstream or configuration failure says, else nothing of it.

    A failure of the provider or of the server's configuration has a message that was written to be told. Anything else
    is a defect of ours, whose text may hold what the caller has no business with: it is logged with its traceback, as
    the REST API logs the 500 it answers, and the answer says that it happened.
    """
    if isinstance(error, UpstreamError | ConfigurationError):
        return _one_line(error)
    log.error(f"Failed to read the station list of {name}.", exc_info=error)
    return "an unexpected error occurred; the server's log has it"


def _wait_of(error: ProviderRateLimitError) -> str:
    """Say the wait a provider asks for, as `Retry-After` would: in seconds, or that none was given."""
    return f"retry after {error.retry_after} s" if error.retry_after else "the provider names no wait"


def _one_line(error: BaseException) -> str:
    """Give an error as one line of text that names its kind, for the warning of a network that failed."""
    text = " ".join(str(error).split())
    return f"{type(error).__name__}: {text}" if text else type(error).__name__


#: what the read of one network gives: its stations that carry an id, and what it warned of
_Read = tuple[pl.DataFrame, list[ResponseWarning]]


def _read_network(
    provider: str,
    network: str,
    declared: StationIdList,
    settings: Settings,
) -> _Read:
    """Read the station list a network declares, down to the stations that carry an id, and what it warned of."""
    begin_response()
    api = Wetterdienst.resolve(provider, network)
    request = api(parameters=[(declared.resolution, declared.dataset)], settings=settings)
    stations = request._stations_for_id_search()  # noqa: SLF001
    # the id columns the list may not have (a network that declares one it does not fill is a defect the tests find)
    # are read as null rather than failing the search
    ids = [
        pl.col(column) if column in stations.columns else pl.lit(None, pl.String).alias(column)
        for column in _ID_COLUMNS
    ]
    frame = stations.select(
        pl.lit(provider).alias("provider"),
        pl.lit(network).alias("network"),
        pl.lit(declared.resolution).alias("resolution"),
        pl.lit(declared.dataset).alias("dataset"),
        "station_id",
        "name",
        "latitude",
        "longitude",
        "elevation",
        *ids,
    ).filter(pl.any_horizontal(pl.col(column).is_not_null() for column in _ID_COLUMNS))
    return frame, recorded_warnings()


@dataclass(frozen=True)
class _Outcome:
    """What the read of one network came to: its entry of `searched`, its stations, and what it warned of."""

    network: SearchedNetwork
    frame: pl.DataFrame | None = None
    warnings: list[ResponseWarning] = field(default_factory=list)
    #: the 429 of a network that was rate-limited, for the wait it asks and for the error a search of nothing raises
    rate_limit: ProviderRateLimitError | None = None


def _submit(pool: ThreadPoolExecutor, fn: Callable[P, T], *args: P.args, **kwargs: P.kwargs) -> Future[T]:
    """Start `fn` in the pool, in a copy of the context of the caller."""
    context = contextvars.copy_context()
    return pool.submit(lambda: context.run(fn, *args, **kwargs))


def _read_networks(declared: list[tuple[str, str, StationIdList]], settings: Settings) -> list[_Outcome]:
    """Read the declared list of every network at once, in the order they are declared.

    A network that fails, answers 429 or needs credentials the settings do not hold is an outcome that says so, and the
    others are read all the same (GH-4303).
    """
    outcomes: list[_Outcome] = []
    with ThreadPoolExecutor(max_workers=MAX_WORKERS, thread_name_prefix="station-id-search") as pool:
        # each network is read in a copy of this context, so that what it warns of is its own: the record of a
        # response is a context variable, which `_read_network` begins anew in the copy
        futures: list[tuple[str, str, StationIdList, Future[_Read]]] = [
            (
                provider,
                network,
                lister,
                _submit(pool, _read_network, provider, network, lister, settings),
            )
            for provider, network, lister in declared
        ]
        for provider, network, lister, future in futures:
            where = (provider, network, lister.resolution, lister.dataset, lister.ids)
            try:
                frame, recorded = future.result()
            except ProviderRateLimitError as e:
                message = f"{e.reason.rstrip('.')}; {_wait_of(e)}"
                outcomes.append(_Outcome(SearchedNetwork(*where, "rate-limited", None, message), rate_limit=e))
            except CredentialMissingError as e:
                outcomes.append(_Outcome(SearchedNetwork(*where, "not-configured", None, str(e))))
            except Exception as e:  # noqa: BLE001
                outcomes.append(
                    _Outcome(SearchedNetwork(*where, "failed", None, _reason_of(e, f"{provider}/{network}")))
                )
            else:
                outcomes.append(_Outcome(SearchedNetwork(*where, "searched", frame.height), frame, recorded))
    return outcomes


def _empty(*, with_match: bool) -> pl.DataFrame:
    """Give the frame of no station: the columns of a list's stations, and with `with_match` those of the answer."""
    floats = {"latitude", "longitude", "elevation"}
    columns = COLUMNS if with_match else COLUMNS[:-2]
    return pl.DataFrame(schema={column: pl.Float64 if column in floats else pl.String for column in columns})


def _wmo_number_of(wmo_id: pl.Expr, wigos_id: pl.Expr) -> pl.Expr:
    """Give the WMO number of a station: its `wmo_id`, else the one its WIGOS identifier of WMO's issuer holds."""
    return pl.coalesce(wmo_id, wmo_id_of_wigos_expr(wigos_id))


def _equivalents(wmo_ids: list[str], wigos_ids: list[str], wmo_of_icao: list[str]) -> dict[str, list[str]]:
    """Give the ids searched besides the ones asked for, because they are equivalent to them.

    The WMO numbers of the WIGOS identifiers of WMO's issuer that were given and of the stations an ICAO code found,
    and the WIGOS identifiers of WMO's issuer of every WMO number searched. The first two kinds come from the request
    alone, so that what a search says it also looked for does not depend on which list answered.
    """
    wmo_of_wigos = [number for wigos_id in wigos_ids if (number := _wmo_of_issuer_wigos(wigos_id)) is not None]
    wmo_equivalent = _unique([*wmo_of_wigos, *wmo_of_icao])
    wigos_equivalent = _unique(f"{WMO_ISSUER_PREFIX}{number}" for number in _unique([*wmo_ids, *wmo_equivalent]))
    return {
        "wmo_id": [number for number in wmo_equivalent if number not in wmo_ids],
        "wigos_id": [identifier for identifier in wigos_equivalent if identifier not in wigos_ids],
    }


#: the ways a station matches, strongest first: its own id before an equivalent one, and the WMO number before the WIGOS
#: identifier before the ICAO code. The index is the rank a row is told by
_MATCHES = (
    ("wmo_id", "direct"),
    ("wigos_id", "direct"),
    ("icao_id", "direct"),
    ("wmo_id", "equivalent"),
    ("wigos_id", "equivalent"),
)


def _match(
    stations: pl.DataFrame,
    wmo_ids: list[str],
    wigos_ids: list[str],
    icao_ids: list[str],
) -> tuple[pl.DataFrame, dict[str, list[str]]]:
    """Select the stations that carry one of the ids, or an id equivalent to it, and say which matched and how.

    A station a list repeats is one row, told by its strongest match. Returns the matching rows with `matched_by` and
    `match`, and the ids searched by an equivalence.
    """
    # the ICAO codes are searched first, for the WMO numbers of the stations they find
    by_icao = pl.col("icao_id").is_in(icao_ids)
    wmo_of_icao = (
        stations.filter(by_icao)
        .select(_wmo_number_of(pl.col("wmo_id"), pl.col("wigos_id")).alias("wmo"))
        .drop_nulls()
        .get_column("wmo")
        .to_list()
    )
    also = _equivalents(wmo_ids, wigos_ids, wmo_of_icao)
    conditions = [
        pl.col("wmo_id").is_in(wmo_ids),
        pl.col("wigos_id").is_in(wigos_ids),
        by_icao,
        pl.col("wmo_id").is_in(also["wmo_id"]),
        pl.col("wigos_id").is_in(also["wigos_id"]),
    ]
    rank = pl.coalesce(
        *(pl.when(condition).then(pl.lit(index, pl.Int8)) for index, condition in enumerate(conditions)),
    )
    found = (
        stations.with_columns(rank.alias("_rank"))
        .filter(pl.col("_rank").is_not_null())
        # the strongest match of a station first, so that the one row kept of a station a list repeats is that one
        .sort("provider", "network", "station_id", "_rank", maintain_order=True)
        .unique(subset=["provider", "network", "station_id"], keep="first", maintain_order=True)
        .with_columns(
            pl.col("_rank")
            .replace_strict(dict(enumerate(by for by, _ in _MATCHES)), return_dtype=pl.String)
            .alias("matched_by"),
            pl.col("_rank")
            .replace_strict(dict(enumerate(how for _, how in _MATCHES)), return_dtype=pl.String)
            .alias("match"),
        )
        .select(COLUMNS)
    )
    return found, also


def _wmo_of_issuer_wigos(wigos_id: str) -> str | None:
    """Give the WMO number a WIGOS identifier of WMO's issuer (``0-20000-0-10381``) holds, else None."""
    if not wigos_id.startswith(WMO_ISSUER_PREFIX):
        return None
    local = wigos_id.removeprefix(WMO_ISSUER_PREFIX)
    return local if len(local) == 5 and local.isdigit() else None


def _unique(values: Sequence[str] | object) -> list[str]:
    """Give the values once each, in the order they come in."""
    return list(dict.fromkeys(cast("Sequence[str]", values)))


def _warn_not_read(entry: SearchedNetwork) -> ResponseWarning | None:
    """Tell, and give, the warning that names a network that was not read, else None.

    Each code is written as its constant where it is told, so that the scan of the documented codes reads it.
    """
    name = f"{entry.provider}/{entry.network}"
    if entry.status == "not-configured":
        message = f"{name} needs credentials the settings do not hold, so it is not searched: {entry.message}"
        warn_response(log, NETWORK_NOT_CONFIGURED, message)
        return {"code": NETWORK_NOT_CONFIGURED, "message": message}
    if entry.status == "rate-limited":
        message = f"{name} is rate-limited and is not searched: {entry.message}"
        warn_response(log, NETWORK_RATE_LIMITED, message)
        return {"code": NETWORK_RATE_LIMITED, "message": message}
    if entry.status == "failed":
        message = f"{name} could not be read and is not searched: {entry.message}"
        warn_response(log, NETWORK_FAILED, message)
        return {"code": NETWORK_FAILED, "message": message}
    return None


def _networks_to_read(
    provider: str | None, network: str | None, *, wants_codes: bool
) -> tuple[list[tuple[str, str, StationIdList]], list[SearchedNetwork], set[tuple[str, str]]]:
    """Choose the networks to read for a search, and which of them have their rows answered.

    The filter says whose rows are answered, not how an id is resolved: an ICAO code finds its WMO number in every list
    that holds ICAO codes, whatever the filter, so that `icao_id=EDDH provider=dwd network=observation` finds DWD's
    station 01975 as it does without a filter (GH-4319). Those lists are read besides the networks of the filter.

    Raises:
        ApiNotFoundError: the filter selects no network that declares a list.

    """
    every_declared, every_failure = _declared_lists()
    declared, import_failures = _narrowed(every_declared, every_failure, provider, network)
    answered = {(entry[0], entry[1]) for entry in declared} | {(e.provider, e.network) for e in import_failures}
    if wants_codes and (provider or network):
        declared = [
            *declared,
            *(entry for entry in every_declared if "icao_id" in entry[2].ids and entry[:2] not in answered),
        ]
    return declared, import_failures, answered


def find_stations_by_id(
    *,
    wmo_id: str | int | Sequence[str | int] | None = None,
    wigos_id: str | Sequence[str] | None = None,
    icao_id: str | Sequence[str] | None = None,
    provider: str | None = None,
    network: str | None = None,
    settings: Settings | None = None,
) -> StationIdSearchResult:
    """Find the stations that carry a WMO number, WIGOS identifier or ICAO code, at every provider that lists them.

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

    Args:
        wmo_id: One WMO number or several, as text or as numbers. One to five digits are read as the number with its
            leading zeros: ``1001`` is ``01001``.
        wigos_id: One WIGOS station identifier or several, ``<series>-<issuer>-<issue number>-<local id>``. One of WMO's
            own issuer, ``0-20000-0-10381``, is the WMO number ``10381`` as well.
        icao_id: One ICAO code or several, in any case. The WMO numbers of the stations it finds are searched too.
        provider: Answer only the networks of this provider, e.g. ``"dwd"``; only their lists are read, besides those
            that hold ICAO codes where an `icao_id` is searched. Left out, every provider.
        network: Answer only the networks of this name, e.g. ``"observation"``: of the `provider` where one is given,
            else of every provider that has a network of that name. Both given, the network of that provider. Left
            out, every network.
        settings: The settings of the host, which the networks read their cache directory, network client and
            credentials from; the process-wide ones where left out.

    Returns:
        StationIdSearchResult: The stations (`df`, with `matched_by` and `match`), the networks that were asked and
            the warnings.

    Raises:
        ValueError: no id is given, or one is not in the notation of its kind.
        ApiNotFoundError: `provider` or `network` names no network that declares a station list for the search (an
            unknown provider or network, or one that publishes no ids with its stations); nothing is read. The
            message lists the networks that can be searched.
        TypeError: an id is neither a text nor a number.
        UpstreamError: every network that was asked failed, so that the search knows nothing: it names them. So does a
            search for `icao_id` alone (no `wmo_id` or `wigos_id`) in which every list that holds ICAO codes and was
            asked failed, whatever the other networks answered. A network that fails while others answer is a warning
            of the answer.
        ProviderRateLimitError: every network that was asked failed or was rate-limited (a 429), and at least one was
            rate-limited: it carries the longest wait asked for; the same for the lists that hold ICAO codes of a
            search for `icao_id` alone. A network that answers 429 while others answer is a `network-rate-limited`
            warning of the answer.

    """
    if wmo_id is None and wigos_id is None and icao_id is None:
        msg = "give at least one of wmo_id, wigos_id and icao_id to search for"
        raise RequestError(msg)
    wmo_ids = search_wmo_id(wmo_id) if wmo_id is not None else []
    wigos_ids = search_wigos_id(wigos_id) if wigos_id is not None else []
    icao_ids = search_icao_id(icao_id) if icao_id is not None else []

    if settings is None:
        from wetterdienst.settings import Settings  # noqa: PLC0415

        settings = Settings()

    provider = (provider or "").strip().lower() or None
    network = (network or "").strip().lower() or None
    declared, import_failures, answered = _networks_to_read(provider, network, wants_codes=bool(icao_ids))
    outcomes = _read_networks(declared, settings)
    # in the order of the registry, the networks that could not be imported where they stand
    order = {
        f"{provider}/{network}": index
        for index, (provider, network) in enumerate(
            (provider, network) for provider, networks in Wetterdienst.registry.items() for network in networks
        )
    }
    outcomes = sorted(
        [*outcomes, *(_Outcome(entry) for entry in import_failures)],
        key=lambda outcome: order[f"{outcome.network.provider}/{outcome.network.network}"],
    )

    warnings: list[ResponseWarning] = []
    frames: list[pl.DataFrame] = []
    for outcome in outcomes:
        if (told := _warn_not_read(outcome.network)) is not None:
            warnings.append(told)
        if outcome.frame is not None:
            frames.append(outcome.frame)
        warnings.extend(w for w in outcome.warnings if w not in warnings)

    # only the networks whose rows are answered decide whether nothing was read: the others only resolve an ICAO code
    _raise_if_nothing_was_read(
        [outcome for outcome in outcomes if (outcome.network.provider, outcome.network.network) in answered]
    )
    if icao_ids and not wmo_ids and not wigos_ids:
        # only a list that holds ICAO codes can resolve them: if all of those failed, an empty answer would read as no
        # station having the code, whichever other networks answered (GH-4598). With a WMO or WIGOS id the others can
        # answer, and the failed lists stay warnings
        _raise_if_nothing_was_read(
            [outcome for outcome in outcomes if "icao_id" in outcome.network.ids],
            asked_of="lists that hold ICAO codes and were asked",
        )

    stations = pl.concat(frames, how="vertical_relaxed") if frames else _empty(with_match=False)
    if stations.is_empty():
        found, also = _empty(with_match=True), _equivalents(wmo_ids, wigos_ids, [])
    else:
        found, also = _match(stations, wmo_ids, wigos_ids, icao_ids)
        if provider or network:
            # the rows of the lists that only resolved an ICAO code are not part of the answer
            found = found.filter(
                pl.concat_str("provider", "network", separator="/").is_in([f"{p}/{n}" for p, n in sorted(answered)])
            )
        found, unchecked = _without_stations_that_have_no_file(found, settings)
        for warning in unchecked:
            log.warning(warning["message"])
            record_response_warning(warning["code"], warning["message"], stations=warning.get("stations"))
        warnings.extend(unchecked)
    return StationIdSearchResult(
        request={"wmo_id": wmo_ids, "wigos_id": wigos_ids, "icao_id": icao_ids},
        also_searched=also,
        df=found,
        searched=[outcome.network for outcome in outcomes],
        warnings=warnings,
        provider=provider,
        network=network,
    )


def _raise_if_nothing_was_read(outcomes: list[_Outcome], *, asked_of: str = "networks that were asked") -> None:
    """Raise the error of a search in which every network that was asked failed or was rate-limited.

    An answer of no station, with a warning for each network, would read as there being no such station: an outage is
    no data. With a 429 among them it is the `ProviderRateLimitError` (the REST API answers it as it answers a 429
    today, a 503 with `Retry-After`), which carries the longest wait of the 429s, since the search is worth repeating
    once all of them have reset; with none it is the `UpstreamError` that names the networks. A network that is merely
    not configured was never asked and does not count; with none asked at all (no key is held and nothing else
    declares a list) there is nothing that failed. `asked_of` names what the outcomes are, for the message.
    """
    asked = [outcome for outcome in outcomes if outcome.network.status != "not-configured"]
    if not asked or any(outcome.network.status == "searched" for outcome in asked):
        return
    named = "; ".join(
        f"{outcome.network.provider}/{outcome.network.network} ({outcome.network.message})" for outcome in asked
    )
    limited = [outcome.rate_limit for outcome in asked if outcome.rate_limit is not None]
    if not limited:
        msg = f"None of the {len(asked)} {asked_of} could be read, so nothing is known of the id: {named}"
        raise UpstreamError(msg)
    waits = [error.retry_after for error in limited if error.retry_after]
    longest = max(waits) if waits else None
    again = f"; the longest wait asked for is {longest} s" if longest else ""
    reason = (
        f"None of the {len(asked)} {asked_of} could be read, {len(limited)} of them because the "
        f"provider limits how often this installation asks, so nothing is known of the id: {named}{again}"
    )
    raise ProviderRateLimitError(limited[0].url, reason, longest)


_Hit = tuple[str, str, str]


def _file_checkers(found: pl.DataFrame, settings: Settings) -> dict[tuple[str, str], Any]:
    """Build the request of each network among the hits whose provider checks the data file of a station."""
    requests: dict[tuple[str, str], Any] = {}
    lists = found.select("provider", "network", "resolution", "dataset").unique(maintain_order=True)
    for provider, network, resolution, dataset in lists.iter_rows():
        api = Wetterdienst.resolve(provider, network)
        if api._checks_station_files:  # noqa: SLF001
            requests[(provider, network)] = api(parameters=[(resolution, dataset)], settings=settings)
    return requests


def _bounded_by_network(hits: list[_Hit]) -> tuple[list[_Hit], dict[str, list[str]]]:
    """Keep the first `MAX_FILE_CHECKS` hits of each network, and name the stations of the rest by network."""
    seen: dict[tuple[str, str], int] = {}
    kept: list[_Hit] = []
    beyond: dict[str, list[str]] = {}
    for provider, network, station_id in hits:
        count = seen.get((provider, network), 0)
        seen[(provider, network)] = count + 1
        if count < MAX_FILE_CHECKS:
            kept.append((provider, network, station_id))
        else:
            beyond.setdefault(f"{provider}/{network}", []).append(station_id)
    return kept, beyond


def _check_files(
    requests: dict[tuple[str, str], Any], hits: list[_Hit]
) -> tuple[set[_Hit], dict[str, list[tuple[str, str]]]]:
    """Ask each hit's network whether the station has its file: the hits that have none, and the checks that failed.

    A failure is kept with its reason, by network, for the warning, and so is a 429 (GH-4303): the row stays, and the
    checks of that network that have not begun are not made, so that the host that refused is not asked again.
    """
    gone: set[_Hit] = set()
    failed: dict[str, list[tuple[str, str]]] = {}
    limited: dict[str, str] = {}
    with ThreadPoolExecutor(max_workers=MAX_WORKERS, thread_name_prefix="station-file-check") as pool:
        futures = [
            (hit, _submit(pool, requests[(hit[0], hit[1])]._station_file_exists, hit[2]))  # noqa: SLF001
            for hit in hits
        ]
        for hit, future in futures:
            provider, network, station_id = hit
            name = f"{provider}/{network}"
            if future.cancelled():
                failed.setdefault(name, []).append((station_id, limited[name]))
                continue
            try:
                exists = future.result()
            except ProviderRateLimitError as e:
                reason = f"rate-limited: {e.reason.rstrip('.')}; {_wait_of(e)}"
                limited.setdefault(name, reason)
                failed.setdefault(name, []).append((station_id, reason))
                for other_hit, other in futures:
                    if other_hit[:2] == (provider, network):
                        other.cancel()
                continue
            except Exception as e:  # noqa: BLE001
                reason = _reason_of(e, f"the data file of {station_id} of {provider}/{network}")
                failed.setdefault(f"{provider}/{network}", []).append((station_id, reason))
                continue
            if not exists:
                log.info(f"{provider}/{network} {station_id} has no data file and is left out of the hits.")
                gone.add(hit)
    return gone, failed


def _without_stations_that_have_no_file(
    found: pl.DataFrame, settings: Settings
) -> tuple[pl.DataFrame, list[ResponseWarning]]:
    """Drop the hits of a network that has no data for the station, where the network checks it (`noaa/ghcn`).

    A list that names stations without data (GHCN's, read without the inventory) is checked for the hits only: one
    request each for the file of the station, at most `MAX_FILE_CHECKS` for a network. A check that cannot be made keeps
    the row and is a `station-file-unchecked` warning that names the station, as is a hit beyond the bound; a 429 is
    such a check, and the network's checks that have not begun are left unmade (GH-4303).
    """
    requests = _file_checkers(found, settings)
    if not requests:
        return found, []
    hits = [
        hit for hit in found.select("provider", "network", "station_id").iter_rows() if (hit[0], hit[1]) in requests
    ]
    checked, beyond = _bounded_by_network(hits)
    gone, failed = _check_files(requests, checked)

    warnings: list[ResponseWarning] = [
        {
            "code": STATION_FILE_UNCHECKED,
            "message": f"{name}: only the first {MAX_FILE_CHECKS} hits are checked for a data file; "
            f"{len(stations)} were not, and stay in the answer.",
            "stations": stations,
        }
        for name, stations in beyond.items()
    ]
    warnings += [
        {
            "code": STATION_FILE_UNCHECKED,
            "message": f"{name}: the data file of {', '.join(station for station, _ in entries)} could not be "
            f"checked ({entries[0][1]}); the station stays in the answer, and may have no data.",
            "stations": [station for station, _ in entries],
        }
        for name, entries in failed.items()
    ]
    if gone:
        keys = [
            {"provider": provider, "network": network, "station_id": station_id}
            for provider, network, station_id in gone
        ]
        found = found.filter(~pl.struct("provider", "network", "station_id").is_in(keys))
    return found, warnings
