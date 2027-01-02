# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The `metadata` block of every JSON answer of the data routes, shared by REST, the command line and MCP (GH-2561).

A stations, values, interpolation, summary or history answer says where its data comes from and may be
used (the licence and the credit line of the provider), what was asked as the library resolved it (the
parameters that `daily/kl` meant, the periods, the window, the stations selected), when it was
retrieved, what it is missing but did not fail on (`warnings`), how much of it there is (`counts`), the
reference system of its positions (`crs`), and the versions of the API and of this shape. The block is
always there; `with_metadata` only adds the heavier parts, the unit, the `aggregation` and the
`timestamp_position` of every parameter and what `quality_flags` holds.

Outside JSON the same information goes into headers (`response_headers`): a CSV or an image has no place
in its body for it. This module imports no web framework, so the command line can use it without the
`restapi` extra.
"""

from __future__ import annotations

import datetime as dt
from typing import TYPE_CHECKING, Any, Literal, cast
from urllib.parse import quote

from pydantic import BaseModel, ConfigDict, Field

from wetterdienst.core.util import falls_with_height
from wetterdienst.metadata.parameter_table import Aggregation  # noqa: TC001 -- pydantic reads it at run time
from wetterdienst.model.metadata import TimestampPosition, quality_flags_of
from wetterdienst.model.partial_answer import header_note
from wetterdienst.model.processing_note import STATION_IDS_NOTE, processing_note
from wetterdienst.model.quality_legend import (
    QualityCode,
    QualityKind,
    quality_legend,
    source_flag_codes,
    source_flag_note,
)
from wetterdienst.model.result import (
    InterpolatedValuesResult,
    StationsFilter,
    StationsResult,
    SummarizedValuesResult,
    Timestamp,
    _License,
    _metadata_of,
    _Producer,
    _Provider,
    describe_producer,
    describe_provider,
)
from wetterdienst.model.unit import Unit, UnitConverter
from wetterdienst.util.datetime import format_timestamp
from wetterdienst.util.response_warnings import (
    ANSWER_TRUNCATED,
    FORECAST_FROM_NOW,
    TIMEOUT_PARTIAL,
    ResponseWarning,
    recorded_warnings,
)

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from wetterdienst.core.station_search import StationIdSearchResult
    from wetterdienst.model.group_statistics import StatisticsResult
    from wetterdienst.model.metadata import ParameterModel
    from wetterdienst.model.result import _ProviderTerms, _ValuesResult
    from wetterdienst.options import Options
    from wetterdienst.provider.dwd.kostra import DwdKostraResult
    from wetterdienst.ui.core import (
        HistoryRequest,
        InterpolationRequest,
        IssuesRequest,
        StationsRequest,
        SummaryRequest,
        ValuesRequest,
    )
    from wetterdienst.util.sources import Sources

#: the version of the REST API contract, reported by `/api/version` and by every answer as `api_version`
API_VERSION = "1"
#: the version of the shape of the `metadata` block, which a stored answer is told apart from a later one by
SCHEMA_VERSION = "1"

#: the most stations whose `station_id` the block lists: an answer of more says how many there are instead
#: (`ids` null, `count` set), so that a listing of a whole network does not carry its ids a second time
MAX_LISTED_STATION_IDS = 100

_QUALITY_FLAGS_DESCRIPTION = (
    "One nullable string per reading, comma-separated. The first token without a `kind:` prefix is the "
    "source's own quality flag as the source writes it. Every further token is `kind:code`: the kinds a "
    "provider publishes beside it (for instance `measurement:T`), `zone:` where the source's timestamps were "
    "shifted to UTC, `suspect:<check>` where a plausibility check in the mode `soft` found the value implausible "
    "and left it (the suspect level of `source` is flagged in either mode), and, always last, `raw:` where a value "
    "was a missing-value marker or a number no sensor can "
    "have produced and is returned as null, with the text the source wrote in its place; a number a check in the "
    "mode `hard` rejected (the bounds you set included) has `rejected:<check>` before it."
)


class StationsSelected(BaseModel):
    """The stations an answer is about."""

    model_config = ConfigDict(extra="forbid")

    filter: StationsFilter = Field(description="How the stations were selected from the network's.")
    count: int = Field(description="How many stations the answer has.")
    ids: list[str] | None = Field(
        description="The `station_id` of every station in the answer, in its order, for an answer of "
        f"{MAX_LISTED_STATION_IDS} stations or fewer; null for one of more, which `count` gives.",
    )


class ResolvedRequest(BaseModel):
    """What was asked for, as the library resolved it rather than as it was typed."""

    model_config = ConfigDict(extra="forbid")

    provider: str
    network: str
    parameters: list[str] = Field(
        description="Every parameter read, as `resolution/dataset/parameter`: `daily/kl` is the list it means.",
    )
    periods: list[str] = Field(description="The periods read, oldest first.")
    start: Timestamp | None = Field(description="Start of the window applied, in UTC; null for no window.")
    end: Timestamp | None = Field(description="End of the window applied, in UTC; null for no window.")
    timezone: str | None = Field(
        default=None,
        description="The `timezone` of a `values` request: a `timestamp` without an offset was read in it, and "
        "`year`, `month`, `day` and `hour` of `filter`, `sort` and `by` by its clock. Timestamps stay UTC. Only there "
        "where one was given.",
    )
    stations: StationsSelected | None = Field(
        description="The stations the answer is about; null for one that is not about stations, the warnings of "
        "`dwd/alerts` and the cells of `dwd/storm_cells`.",
    )


class EstimateRequest(ResolvedRequest):
    """What `interpolate` and `summarize` were asked for: the request as resolved, and the elevation of the point."""

    elevation: float | None = Field(
        description="The elevation of the point the values were made for, in metres above mean sea level: the "
        "`elevation` the request gave; where it gave none and named the point by a `station`, that station's own "
        "elevation, which is what the answer is made at unless another is given. Null where there is none: the "
        "readings are those of the stations as they came.",
    )
    elevation_corrected: list[str] = Field(
        description="The parameters (`resolution/dataset/parameter`) whose readings were brought from each station's "
        "elevation to `elevation` before they were used: the quantities that fall with height (air temperature at 2 m, "
        "the dew point and pressure at station height), and only where `elevation` is not null. Empty where there are "
        "none, which says that the values are the stations' readings as they came. The other parameters are not "
        "corrected whatever `elevation` says.",
    )


class KostraRequestResolved(ResolvedRequest):
    """What `kostra` was asked for: the request as resolved, and the version of KOSTRA-DWD it was answered from."""

    version: str = Field(
        description="The version of KOSTRA-DWD the values are from, as the request names it: `2020` (the current one) "
        "or `2010R` (the previous one, on a coarser grid and with the depth alone).",
    )
    edition: str = Field(description="The version as DWD names it: `KOSTRA-DWD-2020`, `KOSTRA-DWD-2010R`.")


class Counts(BaseModel):
    """How much the answer holds."""

    model_config = ConfigDict(extra="forbid")

    stations: int = Field(description="The stations in the answer; 0 for one that is not about stations.")
    stations_matched: int | None = Field(
        default=None,
        description="Only in the answer of `stations`: how many stations match the request. `stations` is fewer where "
        "the answer was cut: by `rank` (the nearest `rank` of the stations that could be ranked, the best `rank` of "
        "the names that matched) or, for a tool's answer, to the budget of 40,000 characters (`answer-truncated`). "
        "Equal to `stations` where nothing was cut; absent from every other answer.",
    )
    rows: int = Field(
        description="The rows of `values` (one per timestamp in the wide shape, one per value in the long "
        "one), the stations listed, the histories, the issues, the alerts or the storm cells.",
    )


class Crs(BaseModel):
    """The reference system of the positions in the answer."""

    model_config = ConfigDict(extra="forbid")

    code: Literal["EPSG:4326"] = "EPSG:4326"
    name: Literal["WGS 84"] = "WGS 84"
    axis_order: Literal["longitude, latitude"] = Field(
        default="longitude, latitude", description="The order of a GeoJSON position, which RFC 7946 fixes."
    )
    elevation: Literal["metres above mean sea level"] = "metres above mean sea level"


class ParameterInfo(BaseModel):
    """One parameter of the answer, with the unit its values are in."""

    model_config = ConfigDict(extra="forbid")

    resolution: str
    dataset: str
    name: str = Field(description="The canonical name.")
    name_original: str = Field(description="The name the source gives it.")
    description: str | None
    unit_type: str = Field(description="What is measured, which `unit_targets` chooses a unit for.")
    unit: str = Field(
        description="The name of the unit of the values (`degree_celsius`), as `unit_targets` takes it: the target of "
        "the `unit_type` where `convert_units` is on, else the unit the source publishes.",
    )
    unit_symbol: str = Field(description="The symbol of that unit (`°C`).")
    aggregation: Aggregation | None = Field(
        description="What the value is relative to its interval: the name's, else the provider's declaration "
        "where the source states it (`mean`, `max`, `sum`, ...; `instant` is a single reading). Null: not "
        "stated, which is not a reading.",
    )
    timestamp_position: TimestampPosition | None = Field(
        description="Where the timestamp sits in the row's interval: `instant` (when the value was observed), "
        "`start`, `end` or `middle` of it. Null: not stated.",
    )


class SourceQualityFlag(BaseModel):
    """A quality flag the source publishes beside the values of a dataset."""

    model_config = ConfigDict(extra="forbid")

    resolution: str
    dataset: str
    name_original: str
    description: str | None
    codes: list[QualityCode] | None = Field(
        description="The codes this flag takes, as its dataset's documentation lists them (for DWD's observation "
        "network the quality levels of that product, with DWD's words, where DWD publishes a description of it). "
        "Null where the source lists none for this dataset. The `legend`'s codes of the source's own flag are the "
        "union of these over the datasets read.",
    )


class Quality(BaseModel):
    """What the `quality_flags` of a reading holds."""

    model_config = ConfigDict(extra="forbid")

    column: Literal["quality_flags"] = "quality_flags"
    format: str = _QUALITY_FLAGS_DESCRIPTION
    source_flags: list[SourceQualityFlag] = Field(
        description="The quality flags the datasets read publish for the parameters read, which the first token of "
        "`quality_flags` is the code of: where a dataset has several (DWD's daily `climate_summary`: one for the "
        "wind, one for the rest), only those of the parameters read are listed, and each tells its own `codes`.",
    )
    legend: list[QualityKind] = Field(
        description="What the tokens of `quality_flags` mean for this network, in the order of the column: the "
        "source's own flag, its further kinds, and `raw` last. For DWD's observation network the source's own flag "
        "(the quality level QN) lists the levels of the datasets read, with DWD's words and the documents they are "
        "from.",
    )
    source_flag_note: str | None = Field(
        default=None,
        description="Said where this library carries no quality flag of the source, so that `quality_flags` holds "
        "only its own tokens (a source may still publish one that is not read yet, which the note says); null "
        "where it carries one.",
    )


class CatalogueCounts(BaseModel):
    """How much a catalogue of the library holds."""

    model_config = ConfigDict(extra="forbid")

    providers: int
    networks: int
    parameters: int = Field(
        description="How many different parameters (canonical names) the networks listed declare, counted once "
        "however many networks, resolutions and datasets carry one.",
    )


class CatalogueMetadata(BaseModel):
    """The `metadata` block of an answer that is about the library and no provider's data (`/api/providers`).

    The members the block of every answer has that need no provider or request: the versions, the time, the producer
    and the warnings. The terms of each provider are in the answer, one for every provider it lists.
    """

    model_config = ConfigDict(extra="forbid")

    api_version: str
    schema_version: str
    retrieved_at: Timestamp = Field(description="When this answer was made, in UTC.")
    producer: _Producer
    counts: CatalogueCounts
    warnings: list[ResponseWarning] = Field(
        description="What the answer is missing but did not fail on, each with a stable `code` and a `message`: a "
        "network that cannot be imported on this server is left out and told here.",
    )


class CoverageRequestResolved(BaseModel):
    """What `coverage` was asked: the network, and the filters that narrowed it (null where none was given)."""

    model_config = ConfigDict(extra="forbid")

    provider: str
    network: str
    resolutions: list[str] | None = Field(description="Only these resolutions were asked for; null for every one.")
    datasets: list[str] | None = Field(description="Only these datasets were asked for; null for every one.")


class CoverageCounts(BaseModel):
    """How much a `coverage` answer holds."""

    model_config = ConfigDict(extra="forbid")

    resolutions: int = Field(description="The resolutions of the answer that have a dataset.")
    datasets: int
    parameters: int


class CoverageMetadata(BaseModel):
    """The `metadata` block of the answer of `coverage` (`{"metadata": ..., "resolutions": ...}`, GH-4890).

    The members the block of every answer has that need no provider's data: the versions, the time, the producer, the
    network that was asked about, what the answer counts and the warnings. The terms of the provider are `providers`'.
    """

    model_config = ConfigDict(extra="forbid")

    api_version: str
    schema_version: str
    retrieved_at: Timestamp = Field(description="When this answer was made, in UTC.")
    producer: _Producer
    request: CoverageRequestResolved
    counts: CoverageCounts
    warnings: list[ResponseWarning] = Field(
        description="What the answer is missing but did not fail on, each with a stable `code` and a `message`: the "
        "note of a tool's answer cut to the budget (`answer-truncated`), a renamed name that was used.",
    )


class GlossaryRequestResolved(BaseModel):
    """What `glossary` was asked: the filters (null where none was given)."""

    model_config = ConfigDict(extra="forbid")

    parameter: str | None = Field(description="Only the names that hold this text; null for every one.")
    unit_type: str | None = Field(description="Only this quantity; null for every one.")
    limit: int | None = Field(description="At most this many entries; null for no limit.")


class GlossaryCounts(BaseModel):
    """How much a `glossary` answer holds."""

    model_config = ConfigDict(extra="forbid")

    parameters: int = Field(description="The entries of the answer.")


class GlossaryMetadata(BaseModel):
    """The `metadata` block of the answer of `glossary` (`{"metadata": ..., "parameters": [...]}`, GH-4890).

    The versions, the time, the producer, what was asked, how many entries there are and the warnings: a renamed
    parameter that was searched by its old name is told here (`deprecated-parameter`), which a bare list had no place
    for.
    """

    model_config = ConfigDict(extra="forbid")

    api_version: str
    schema_version: str
    retrieved_at: Timestamp = Field(description="When this answer was made, in UTC.")
    producer: _Producer
    request: GlossaryRequestResolved
    counts: GlossaryCounts
    warnings: list[ResponseWarning] = Field(
        description="What the answer is missing but did not fail on, each with a stable `code` and a `message`: the "
        "note of a tool's answer cut to the budget (`answer-truncated`), a renamed name that was used "
        "(`deprecated-parameter`).",
    )


class StationIdsSearched(BaseModel):
    """A network the search for a WMO, WIGOS or ICAO id asked, the list it read and what came of it."""

    model_config = ConfigDict(extra="forbid")

    provider: str
    network: str
    resolution: str | None = Field(
        description="The resolution of the station list read: another one may list other stations. Null for a network "
        "that cannot be imported on this server, whose declaration is not known.",
    )
    dataset: str | None = Field(
        description="The dataset of the station list read: another one may list other stations; null as `resolution`.",
    )
    ids: list[str] = Field(description="The id columns the list fills: `wmo_id`, `wigos_id` and `icao_id`.")
    status: Literal["searched", "failed", "not-configured", "rate-limited"] = Field(
        description="`searched` for a list that was read; `failed` for one that could not be, which a warning names; "
        "`not-configured` for a network that needs credentials the server does not hold, which a warning names; "
        "`rate-limited` for a network whose provider answered 429, which a warning names with the wait it asks for.",
    )
    stations_with_ids: int | None = Field(
        description="How many stations of the list carry at least one id; null for a list that was not read.",
    )
    message: str | None = Field(description="Why a list that was not read was not; null for one that was.")


class StationIdsAlsoSearched(BaseModel):
    """The ids searched besides the ones given, because they are equivalent to them."""

    model_config = ConfigDict(extra="forbid")

    wmo_id: list[str] = Field(
        description="WMO numbers: those of a WIGOS identifier of WMO's issuer (`0-20000-0-<number>`) that was given, "
        "and of the stations an ICAO code found.",
    )
    wigos_id: list[str] = Field(
        description="WIGOS identifiers of WMO's issuer (`0-20000-0-<number>`) of every WMO number searched.",
    )


class StationIdsRequestInfo(BaseModel):
    """What was asked: the ids given, each in the notation of its column, the filters, and the ids searched besides."""

    model_config = ConfigDict(extra="forbid")

    wmo_id: list[str]
    wigos_id: list[str]
    icao_id: list[str]
    provider: str | None = Field(
        description="The `provider` filter as it was read (lower case), null where none was given: only the rows of "
        "its networks are answered."
    )
    network: str | None = Field(
        description="The `network` filter as it was read (lower case), null where none was given: only the rows of "
        "networks of that name are answered."
    )
    also_searched: StationIdsAlsoSearched


class StationIdsProvider(BaseModel):
    """A provider that has a station in the answer: who published its list, and under which terms."""

    model_config = ConfigDict(extra="forbid")

    provider: str = Field(description="The name a request calls it by, `dwd`.")
    name_local: str
    name_english: str
    country: str
    copyright: str
    url: str
    license: _License | None = Field(
        description="The terms the provider publishes its data under; null where it states none.",
    )
    attribution: str | None = Field(description="The credit line to cite; null where the provider states none.")


class StationIdsCounts(BaseModel):
    """How much a search for an id found, and how many of the networks answered."""

    model_config = ConfigDict(extra="forbid")

    stations: int = Field(description="How many stations (rows) the answer has.")
    stations_matched: int = Field(
        description="How many stations the search found: more than `stations` where a tool's answer was cut to its "
        "budget of 40,000 characters (`answer-truncated`), and equal to it otherwise.",
    )
    providers: int = Field(description="How many providers have a station in it.")
    networks_searched: int = Field(description="How many networks were asked.")
    networks_answered: int = Field(description="How many of them read their list.")


class StationIdsMetadata(BaseModel):
    """The `metadata` block of the answer of a search for a WMO, WIGOS or ICAO id (`/api/station-ids`).

    The answer holds the stations of several providers, so the block has no one `provider`: `providers` gives the
    licence and the credit line of each provider that has a station in the answer, and `searched` tells every network
    that was asked, with its list. The versions, the time, the producer, the processing note and the warnings are the
    members every block has.
    """

    model_config = ConfigDict(extra="forbid")

    api_version: str
    schema_version: str
    retrieved_at: Timestamp = Field(description="When this answer was made, in UTC.")
    producer: _Producer
    processing_note: str = Field(
        description="What wetterdienst did to the data: the stations were taken from each provider's station list, "
        "reshaped into a uniform table, and selected by the id, and by the ids equivalent to it.",
    )
    request: StationIdsRequestInfo
    counts: StationIdsCounts
    searched: list[StationIdsSearched] = Field(
        description="Every network the search asked, each with the list it read and what came of it.",
    )
    providers: list[StationIdsProvider] = Field(
        description="The providers that have a station in the answer, with their licence and credit line.",
    )
    warnings: list[ResponseWarning] = Field(
        description="What the answer is missing but did not fail on, each with a stable `code` and a `message`: a "
        "network whose list could not be read (`network-failed`), that needs credentials the server does not "
        "hold (`network-not-configured`) or whose provider answered 429 (`network-rate-limited`) is left out of the "
        "search and told here.",
    )


class SearchOptions(BaseModel):
    """The row options of the request as they were read, null for one that was not given."""

    model_config = ConfigDict(extra="forbid")

    filter: str | None = Field(description="The conditions, as read: `value<=-20,month=12|1|2`.")
    sort: str | None = Field(description="The sort keys, as read: `-value`, `month,day`.")
    first: int | None = Field(description="How many rows of each group were kept, the ties of the last included.")
    by: str | None = Field(
        description="The groups `first` counted in as read: `station_id` or `none` or a list; null for the default, "
        "the station.",
    )
    max_rows: int | None = Field(description="The most rows the answer was cut to, as the last step; null for no cap.")


class SearchWindow(BaseModel):
    """The window the request read, in UTC."""

    model_config = ConfigDict(extra="forbid")

    start: Timestamp | None = Field(description="Start of the window; null where the request has none.")
    end: Timestamp | None = Field(description="End of the window; null where the request has none.")


class SearchTotals(BaseModel):
    """What the whole answer searched, summed over its series."""

    model_config = ConfigDict(extra="forbid")

    stations_read: int | None = Field(
        description="How many stations the walk read, those with no value in the window included; null for a result "
        "that did not walk (`selected_rows`). `stations_with_values` of them have a series.",
    )
    stations_with_values: int = Field(description="How many stations have at least one value searched.")
    series: int = Field(description="How many stations and parameters were searched (also those that are not listed).")
    searched: int = Field(description="The values searched in all.")
    expected: int | None = Field(
        description="The values the request covers, in all (see `series[].expected`); null where one series has none "
        "to give.",
    )
    gaps: int | None = Field(
        description="The values the series lack inside their own span, in all; null where one series has none to give.",
    )
    matched: int = Field(
        description="The rows the options chose of the values searched, before `max_rows` cut them: the rows of the "
        "frame, so in the wide shape a row counts once, not once for each parameter.",
    )
    returned: int = Field(
        description="The rows of the answer, as `counts.rows` has them: `matched`, or fewer where `max_rows` cut the "
        "answer.",
    )


class SearchedSeries(BaseModel):
    """What was searched of one parameter of one station, from when to when, and what of it is in the answer."""

    model_config = ConfigDict(extra="forbid")

    station_id: str
    name: str | None = Field(description="The name of the station, null where the provider has none.")
    resolution: str
    dataset: str
    parameter: str = Field(description="The name the answer's rows have.")
    first_timestamp: Timestamp | None = Field(
        description="The timestamp of the first value searched, in UTC; null where none. The series is searched from "
        "here, whatever the station's record or the window say.",
    )
    last_timestamp: Timestamp | None = Field(
        description="The timestamp of the last value searched, in UTC; null where none."
    )
    searched: int = Field(
        description="The values searched: readings with a value, after the plausibility rules and the conversion of "
        "units, within the window.",
    )
    expected: int | None = Field(
        description="The values the request covers, in the steps of the resolution (calendar months and years for the "
        "monthly and annual): with a `timestamp` window from its start to its end or to the last complete reading, "
        "whichever is earlier, so that a window that begins before `first`, a series that ended before the window "
        "does and a year that is not over are incomplete; without one from `first` to `last`. `expected` minus "
        "`searched` is what is missing. Null where the resolution has no fixed step, for a forecast, and where the "
        "series is coarser than its resolution (a value every 12 hours in an hourly dataset: almost none of its steps "
        "is as short as the resolution's).",
    )
    gaps: int | None = Field(
        description="The values the series lacks between `first` and `last`, whatever the window says: null where the "
        "resolution has no fixed step, for a forecast, where the series is coarser than its resolution, and for a "
        "series with no value (its `expected` is then the window, all of it missing).",
    )
    matched: int = Field(
        description="The rows the options chose from this station and parameter (in the wide shape the rows of its "
        "station and resolution, which hold every parameter).",
    )
    returned: int = Field(
        description="The rows of the answer from this station and parameter: `matched`, or fewer where `max_rows` "
        "cut the answer, which keeps its first rows over all stations and parameters.",
    )


class Search(BaseModel):
    """What the row options looked at, so that a reader knows whether the search was complete.

    The options are `filter`, `sort`, `first`, `by` and `max_rows`; given where the request has one of them. Counted
    before the options choose: per station and parameter from when
    to when (`first`, `last`) it was searched, how many `searched` values that is, of the `expected`, the `matched` rows
    the options chose and the `returned` rows that are in the answer (`max_rows` may return fewer than matched). The
    `warnings` of the block say what else was left out (a file skipped, a source that fell back to another, rows cut by
    `max_rows` as `rows-capped`, an answer cut to fit a tool); an empty answer reports as well.
    """

    model_config = ConfigDict(extra="forbid")

    options: SearchOptions
    window: SearchWindow = Field(
        description="The window the request read: a provider that needs one names it here, and where there is none "
        "everything the provider holds for the stations was searched.",
    )
    series: list[SearchedSeries] = Field(
        description="One entry per station and parameter, at most 100; `totals.series` counts them all. A series is "
        "searched from its `first` to its `last` value, which need not be the period of the station or the window.",
    )
    series_omitted: int = Field(description="How many series `totals` counts that `series` does not list.")
    totals: SearchTotals


class StatisticsOptions(BaseModel):
    """The options of a `statistics` request as they were read, with their defaults."""

    model_config = ConfigDict(extra="forbid")

    aggregate: list[str] = Field(description="What was computed per group, in the order asked.")
    filter: str | None = Field(description="The conditions, as read: `value<0,month=12|1|2`.")
    by: list[str] = Field(description="The columns the groups are made of besides the series, in calendar order.")
    per: str = Field(description="Over what `first` counted: `station` or `none`.")
    having: str | None = Field(description="The conditions on the results, as read.")
    sort: str | None = Field(description="The sort keys, as read.")
    first: int | None = Field(description="How many groups were kept, exactly, in the `sort` order.")
    year_start: int = Field(description="The month a `year` began: 1 is the calendar year.")
    max_missing: int = Field(
        description="How many values a group could lack and still get a `mean`, a `sum` and percentiles."
    )
    max_rows: int | None = Field(description="The most groups the answer was cut to, as the last step.")
    max_missing_run: int | None = Field(description="The most values a group could lack in a row; null: no limit.")
    window: str | None = Field(description="The moving window the values were read through, as read; null: none.")
    timezone: str | None = Field(
        description="The time zone whose calendar the groups and the conditions follow; null: UTC.",
    )
    plausibility: dict[str, Literal["hard", "soft"]] = Field(
        description="The mode each plausibility check ran with. A `hard` one withholds a value; `floor` sets it to 0.",
    )
    value_limits: dict[str, list[float | None]] | None = Field(
        description="`value_limits` entries bounding a parameter of a requested dataset, `[low, high]`; or null.",
    )
    reference: str | None = Field(description="The reference period of the normals, as `1991/2020`; null: none.")
    normals: bool = Field(description="Whether the groups are the normals of `reference` alone.")
    trend: bool = Field(description="Whether each series has `trends`.")


class StatisticsTotals(BaseModel):
    """What the whole answer searched and made, summed over its series."""

    model_config = ConfigDict(extra="forbid")

    stations_read: int | None = Field(
        description="How many stations the walk read, those with no value in the window included; null for a result "
        "that did not walk. `stations_with_values` of them have a series.",
    )
    stations_with_values: int = Field(description="How many stations have at least one value searched.")
    series: int = Field(description="How many stations and parameters were searched (also those that are not listed).")
    searched: int = Field(description="The values searched in all, before any condition of `filter`.")
    expected: int | None = Field(
        description="The values the request covers, in all (see `series[].expected`); null where one series has none "
        "to give.",
    )
    gaps: int | None = Field(
        description="The values the series lack inside their own span, in all; null where one series has none to give.",
    )
    groups: int = Field(
        description="All the groups of the series: those that are rows and those that are not (`groups_not_listed`).",
    )
    groups_not_listed: int = Field(
        description="The groups wholly before the first or after the last value of their series that have none: "
        "counted, no rows. A hole inside the record is a row.",
    )
    groups_incomplete: int = Field(
        description="The rows that are not complete: they lack more values than `max_missing` allows, or have none.",
    )
    groups_matched: int = Field(description="The rows left after `having`, before `sort`, `first` and `max_rows`.")
    groups_returned: int = Field(description="The groups of the answer, as `counts.rows` has them.")


class StatisticsSearch(BaseModel):
    """What `statistics` looked at: the options as read, the window and the totals."""

    model_config = ConfigDict(extra="forbid")

    options: StatisticsOptions
    window: SearchWindow = Field(
        description="The window the request read; where there is none every value of the stations was searched.",
    )
    totals: StatisticsTotals


#: how many files a `metadata` block lists: about 4 MB of JSON
MAX_LISTED_SOURCES = 10_000


class SourceInfo(BaseModel):
    """One file the values were read from."""

    model_config = ConfigDict(extra="forbid")

    url: str = Field(
        description="The address asked for, without user information and, unless the provider's query only names what "
        "was asked, without the query (`…`).",
    )
    status: Literal["read", "not_found", "failed", "unreadable"] = Field(
        description="`read`, `not_found` (the provider answered 404), `failed` or `unreadable` (it arrived and could "
        "not be read).",
    )
    last_modified: Timestamp | None = Field(
        description="What the provider's `Last-Modified` header said of the file; null where it said none that can "
        "be a file's.",
    )
    fetched_at: Timestamp | None = Field(
        description="When the copy read was downloaded, or last confirmed as unchanged by the provider; null where "
        "that is not known.",
    )
    from_cache: bool | None = Field(description="Whether the copy was served from the cache.")
    sha256: str | None = Field(
        description="SHA-256 of the body as read (an archive as it is, `Content-Encoding` undone)."
    )
    bytes: int | None = Field(description="The size of that body.")


def _sources_of(sources: Sources | None) -> dict[str, Any]:
    """Give the `sources` fields of a block, none where the request did not ask."""
    if sources is None:
        return {}
    files = [
        SourceInfo(
            url=file.url,
            status=file.status,
            last_modified=None if file.last_modified is None else format_timestamp(file.last_modified),
            fetched_at=None if file.fetched_at is None else format_timestamp(file.fetched_at),
            from_cache=file.from_cache,
            sha256=file.sha256,
            bytes=file.bytes,
        )
        for file in sources.files[:MAX_LISTED_SOURCES]
    ]
    return {"sources": files, "sources_complete": sources.complete and len(sources.files) <= MAX_LISTED_SOURCES}


class ResponseMetadata(BaseModel):
    """The `metadata` block of an answer."""

    model_config = ConfigDict(extra="forbid")

    api_version: str
    schema_version: str
    retrieved_at: Timestamp = Field(description="When this answer was made, in UTC.")
    data_updated_at: Timestamp | None = Field(
        description="When the source says the data of this answer was last updated, in UTC: the newest such date "
        "over what the answer was read from (a file without a date adds none), as the source states it, and "
        "not the time the answer was made (`retrieved_at`). Null where the source states none or the library does not "
        "read it for the network, as for a list of stations and a streamed answer (NDJSON, CSV), whose head goes out "
        "before the newest date is known. It is the date the source reported when the answer was made, with the copy "
        "of the listing or file it was read from: it may lag a file refreshed since by up to the time the listing is "
        "cached.",
    )
    provider: _Provider = Field(
        description="Who published the data, under which licence (`license`, null where the provider states "
        "none) and with which credit line: `attribution` is the credit line to cite, `copyright` the rights holder's "
        "notice, shown for information.",
    )
    producer: _Producer
    processing_note: str = Field(
        description="What wetterdienst did to the data: it was reshaped into a uniform table and its units "
        "converted where they differ. The answers of `interpolate` and `summarize` add that the values were selected "
        "or calculated from the provider's readings, those of `storm_cells` that the "
        "direction of a cell is calculated from its forecast track, and those of `kostra` that the values are DWD's "
        "statistics of the grid cell of the point. The same "
        "text for every provider and licence, so that a licence that asks for changes to be indicated has them said; "
        "no legal advice.",
    )
    request: ResolvedRequest
    counts: Counts
    crs: Crs
    warnings: list[ResponseWarning] = Field(
        description="What the answer is missing but did not fail on, each with a stable `code` and a `message`.",
    )
    search: Search | None = Field(
        default=None,
        description="What `filter`, `sort`, `first`, `by` and `max_rows` searched, per station and parameter: present "
        "with one of them, also where no row matched. A streamed answer that chooses its rows station by station "
        "(a `filter` alone) has it in the `end` line of NDJSON and not in the first, which goes out before the "
        "search is done; one that chooses before it begins (`sort`, `first`) has it in the first line. A CSV has the "
        "totals of `searched`, `expected` and `matched` in headers where the rows were chosen before it began.",
    )
    sources: list[SourceInfo] | None = Field(
        default=None,
        description="With `with_sources` only: the files the values were read from, sorted by URL. Files read, not "
        "those a row came from: a file read for a station that gave no row is listed, and so is one of a period the "
        "window left nothing of, or a station list that was read while the values were collected.",
    )
    sources_complete: bool | None = Field(
        default=None,
        description="With `with_sources` only: false where `sources` may miss a file, or lists only the first "
        f"{MAX_LISTED_SOURCES:,}.",
    )
    parameters: list[ParameterInfo] | None = Field(default=None, description="With `with_metadata` only.")
    quality: Quality | None = Field(default=None, description="With `with_metadata` only.")


class EstimateMetadata(ResponseMetadata):
    """The `metadata` block of the answer of `interpolate` and `summarize`: that of `values`, with the elevation."""

    # a pydantic field narrowed by a subclass: read through the base, never assigned, and the schema needs it
    request: EstimateRequest  # ty: ignore[incompatible-mutable-override]


class KostraMetadata(ResponseMetadata):
    """The `metadata` block of the answer of `kostra`: that of `values`, with the version of KOSTRA-DWD."""

    # a pydantic field narrowed by a subclass: read through the base, never assigned, and the schema needs it
    request: KostraRequestResolved  # ty: ignore[incompatible-mutable-override]


class StatisticsMetadata(ResponseMetadata):
    """The `metadata` block of the answer of `statistics`: that of `values`, with the search of the groups."""

    # the search of `statistics` is its own model, not a `Search` (the block of the row options): the schema says so
    search: StatisticsSearch | None = Field(  # ty: ignore[incompatible-attribute-override]
        default=None,
        description="What the options looked at and made: the options as read (with their defaults), the window, and "
        "the totals of the values searched and the groups made, found and returned. The series themselves, with "
        "what was searched of each and the statistics over their groups, are the `series` of the answer.",
    )


# the parts that only `with_metadata` asks for
_HEAVY = {"parameters", "quality"}


def _unit_of(parameter: ParameterModel, options: Options, converter: UnitConverter) -> Unit:
    """Give the unit the values of a parameter are in: the target unit, or the source's where nothing is converted."""
    if options.convert_units:
        return converter.targets[parameter.unit_type]
    return converter.get_unit(parameter.unit, parameter.unit_type)


def _retrieved_at() -> str:
    """Write the time an answer is made at."""
    return format_timestamp(dt.datetime.now(dt.UTC))


def _unique(values: Any) -> list[str]:  # noqa: ANN401
    """Keep the first occurrence of each value, in order."""
    return list(dict.fromkeys(str(value) for value in values))


def response_metadata(
    result: StationsResult | _ValuesResult[Any, Any],
    request: StationsRequest | ValuesRequest | InterpolationRequest | SummaryRequest | HistoryRequest,
    *,
    heavy: bool | None = None,
    rows: int | None = None,
) -> ResponseMetadata:
    """Build the block of the answer to `request`, which `result` is the result of.

    `heavy` adds the units and the quality legend, and is what `with_metadata` of the request asks for
    by default. `rows` is given where the answer holds something other than the rows of the result's frame. The
    answer to a `stations` request says how many stations match (`counts.stations_matched`), no other does.
    """
    from wetterdienst.ui.core import StationsRequest  # noqa: PLC0415

    block = result_metadata(
        result,
        provider=request.provider,
        network=request.network,
        heavy=request.with_metadata if heavy is None else heavy,
        rows=rows,
        matched=isinstance(request, StationsRequest),
    )
    if timezone := getattr(request, "timezone", None):
        # `statistics` has it in the options of its search
        block.request.timezone = timezone
    return block


def _stations_matched(result: StationsResult | _ValuesResult[Any, Any], listed: int) -> int | None:
    """Give how many stations the selection of a stations result found: its own count, or the `listed` ones."""
    if not isinstance(result, StationsResult):
        return None
    # never fewer than the stations listed
    return listed if result._matched is None else max(result._matched, listed)  # noqa: SLF001


def _with_elevation(
    block: ResponseMetadata, result: InterpolatedValuesResult | SummarizedValuesResult
) -> EstimateMetadata:
    """Give the block of an estimate the elevation it was made at, and what of it was corrected for (GH-4473).

    The elevation is the one the result was made at, which a point named by a station has without being given one.
    What is corrected is the parameter's own: the table declares a `lapse_rate` or `barometric` for the quantities that
    fall with height (`falls_with_height`), and the correction is made where there is an elevation.
    """
    elevation = result.elevation
    corrected = _unique(
        f"{p.dataset.resolution.name}/{p.dataset.name}/{p.name}"
        for p in result.stations.parameters
        if elevation is not None and falls_with_height(p.name)
    )
    request = EstimateRequest(**block.request.model_dump(), elevation=elevation, elevation_corrected=corrected)
    return EstimateMetadata.model_validate({**dict(block), "request": request})


def listed_stations(result: StationsResult | _ValuesResult[Any, Any]) -> list[str]:
    """Give the ids of the stations a `result` holds, in order: the block counts them and, up to a limit, lists them."""
    stations_frame = result.df if isinstance(result, StationsResult) else result.df_stations
    return _unique(stations_frame.get_column("station_id")) if "station_id" in stations_frame.columns else []


def result_metadata(
    result: StationsResult | _ValuesResult[Any, Any],
    *,
    provider: str,
    network: str,
    heavy: bool,
    rows: int | None = None,
    matched: bool = False,
    warnings: Sequence[ResponseWarning] | None = None,
) -> ResponseMetadata:
    """Build the block of an answer made from `result` when the request does not name the provider and network.

    `response_metadata` is this for the requests that name them. `matched` adds `counts.stations_matched`, for the
    answer that lists the stations of a `StationsResult`: the stations the selection found, which are more than the
    ones in `result.df` where a `rank` or the budget of a tool's answer cut them (GH-4472). `warnings` are the
    answer's, the record of the request being served where none are given (a library call gives its result's,
    GH-4895).
    """
    stations = result if isinstance(result, StationsResult) else result.stations
    ids = listed_stations(result)
    parameters = stations.parameters
    block = ResponseMetadata(
        api_version=API_VERSION,
        schema_version=SCHEMA_VERSION,
        retrieved_at=_retrieved_at(),
        **_metadata_of(
            stations,
            None if isinstance(result, StationsResult) else result.data_updated_at,
            derived=not isinstance(result, StationsResult) and result._derived,  # noqa: SLF001
        ),
        request=ResolvedRequest(
            provider=provider.lower(),
            network=network.lower(),
            parameters=_unique(f"{p.dataset.resolution.name}/{p.dataset.name}/{p.name}" for p in parameters),
            periods=[period.value for period in sorted(stations.request._periods_read())],  # noqa: SLF001
            start=format_timestamp(stations.start) if stations.start else None,
            end=format_timestamp(stations.end) if stations.end else None,
            # a values result names the zone it was read with, whoever asks for the block (a file, the library)
            timezone=getattr(result, "timezone", None),
            stations=StationsSelected(
                filter=stations._stations_filter.value,  # noqa: SLF001
                count=len(ids),
                ids=ids if len(ids) <= MAX_LISTED_STATION_IDS else None,
            ),
        ),
        counts=Counts(
            stations=len(ids),
            stations_matched=_stations_matched(result, len(ids)) if matched else None,
            rows=result.df.height if rows is None else rows,
        ),
        crs=Crs(),
        warnings=recorded_warnings() if warnings is None else list(warnings),
        **_sources_of(getattr(result, "sources", None)),
    )
    if isinstance(result, InterpolatedValuesResult | SummarizedValuesResult):
        block = _with_elevation(block, result)
    searched = None if isinstance(result, StationsResult) else getattr(result, "search", None)
    if searched is not None:
        block.search = Search.model_validate(searched.to_dict())
    if heavy:
        block.parameters = parameter_infos(stations)
        read_datasets = list({id(p.dataset): p.dataset for p in parameters}.values())
        block.quality = Quality(
            legend=quality_legend(provider, network, [f"{d.resolution.name}/{d.name}" for d in read_datasets]),
            source_flag_note=source_flag_note(provider, network),
            source_flags=[
                SourceQualityFlag(
                    resolution=dataset.resolution.name,
                    dataset=dataset.name,
                    name_original=flag.name_original,
                    description=flag.description,
                    codes=source_flag_codes(provider, network, f"{dataset.resolution.name}/{dataset.name}"),
                )
                for dataset in read_datasets
                for flag in quality_flags_of(dataset, [p for p in parameters if p.dataset is dataset])
            ],
        )
    return block


def parameter_infos(stations: StationsResult) -> list[ParameterInfo]:
    """Describe the parameters of a result: the unit its values are in, what they are relative to, and the rest.

    The `parameters` of a `with_metadata` block, and the units of the column lines of the compact format, which
    always carries them.
    """
    options = stations.options
    converter = UnitConverter()
    converter.update_targets(options.unit_targets)
    infos = []
    for p in stations.parameters:
        unit = _unit_of(p, options, converter)
        infos.append(
            ParameterInfo(
                resolution=p.dataset.resolution.name,
                dataset=p.dataset.name,
                name=p.name,
                name_original=p.name_original,
                description=p.description,
                unit_type=p.unit_type,
                unit=unit.name,
                unit_symbol=unit.symbol,
                aggregation=p.effective_aggregation,
                timestamp_position=p.effective_timestamp_position,
            )
        )
    return infos


def statistics_metadata(
    result: StatisticsResult, *, provider: str, network: str, warnings: Sequence[ResponseWarning] | None = None
) -> StatisticsMetadata:
    """Build the block of the answer of `statistics` (`/api/statistics`): that of `values` and the groups' search.

    `warnings` are the answer's, the record of the request being served where none are given (GH-4895).
    """
    from wetterdienst.model.processing_note import REFERENCE_NOTE, STATISTICS_NOTE  # noqa: PLC0415

    stations = result.stations
    ids = _unique(series.station_id for series in result.series)
    # the stations searched, those whose series kept no group under `per=none` included
    searched = _unique(series.station_id for series in [*result.series, *result.left_out])
    search = StatisticsSearch.model_validate(result.search())
    return StatisticsMetadata(
        api_version=API_VERSION,
        schema_version=SCHEMA_VERSION,
        retrieved_at=_retrieved_at(),
        **describe_provider(
            stations.request.metadata,
            result.data_updated_at,
            calculated=f"{STATISTICS_NOTE} {REFERENCE_NOTE}" if result.plan.reference else STATISTICS_NOTE,
        ),
        request=ResolvedRequest(
            provider=provider.lower(),
            network=network.lower(),
            parameters=_unique(f"{p.dataset.resolution.name}/{p.dataset.name}/{p.name}" for p in stations.parameters),
            periods=[period.value for period in sorted(stations.request._periods_read())],  # noqa: SLF001
            start=format_timestamp(stations.start) if stations.start else None,
            end=format_timestamp(stations.end) if stations.end else None,
            stations=StationsSelected(
                filter=stations._stations_filter.value,  # noqa: SLF001
                count=len(searched),
                ids=searched if len(searched) <= MAX_LISTED_STATION_IDS else None,
            ),
        ),
        **_sources_of(result.sources),
        counts=Counts(stations=len(ids), rows=search.totals.groups_returned),
        crs=Crs(),
        warnings=recorded_warnings() if warnings is None else list(warnings),
        search=search,
    )


def catalogue_metadata(*, providers: int, networks: int, parameters: int) -> CatalogueMetadata:
    """Build the block of an answer about the library's providers."""
    return CatalogueMetadata(
        api_version=API_VERSION,
        schema_version=SCHEMA_VERSION,
        retrieved_at=_retrieved_at(),
        producer=describe_producer(),
        counts=CatalogueCounts(providers=providers, networks=networks, parameters=parameters),
        warnings=recorded_warnings(),
    )


def coverage_answer(
    coverage: Mapping[str, Any],
    *,
    provider: str,
    network: str,
    resolutions: Sequence[str] | None = None,
    datasets: Sequence[str] | None = None,
    note: str | None = None,
) -> dict[str, Any]:
    """Write the answer of `coverage` as the JSON has it: `{"metadata": {...}, "resolutions": {...}}` (GH-4890).

    `coverage` is what `TimeseriesRequest.discover()` returns, keyed by resolution; the block says which network it is
    of, what was asked, how much there is and the warnings recorded for the request. `note` is the note of a tool's
    answer cut to the budget (`fit_coverage`), which is the `answer-truncated` warning of the block: the answer has no
    other place for text, and no resolution's `description` is bent to carry it any more.
    """
    warnings = [*recorded_warnings(), *([ResponseWarning(code=ANSWER_TRUNCATED, message=note)] if note else [])]
    bodies = list(coverage.values())
    metadata = CoverageMetadata(
        api_version=API_VERSION,
        schema_version=SCHEMA_VERSION,
        retrieved_at=_retrieved_at(),
        producer=describe_producer(),
        request=CoverageRequestResolved(
            provider=provider.strip().lower(),
            network=network.strip().lower(),
            resolutions=list(resolutions) if resolutions else None,
            datasets=list(datasets) if datasets else None,
        ),
        counts=CoverageCounts(
            resolutions=sum(1 for body in bodies if body["datasets"]),
            datasets=sum(len(body["datasets"]) for body in bodies),
            parameters=sum(len(dataset["parameters"]) for body in bodies for dataset in body["datasets"].values()),
        ),
        warnings=warnings,
    )
    return {"metadata": metadata.model_dump(mode="json"), "resolutions": coverage}


def glossary_answer(
    entries: Sequence[Mapping[str, Any]],
    *,
    parameter: str | None = None,
    unit_type: str | None = None,
    limit: int | None = None,
    warnings: Sequence[Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """Write the answer of `glossary` as the JSON has it: `{"metadata": {...}, "parameters": [...]}` (GH-4890).

    `warnings` are those of the request (`recorded_warnings()` where none are given), a renamed name that was searched
    by its old name (`deprecated-parameter`) and the note of a tool's answer cut to the budget (`answer-truncated`,
    `fit_glossary`), which the bare list this answer was had no place for.
    """
    metadata = GlossaryMetadata(
        api_version=API_VERSION,
        schema_version=SCHEMA_VERSION,
        retrieved_at=_retrieved_at(),
        producer=describe_producer(),
        request=GlossaryRequestResolved(parameter=parameter, unit_type=unit_type, limit=limit),
        counts=GlossaryCounts(parameters=len(entries)),
        warnings=cast("list[ResponseWarning]", list(recorded_warnings() if warnings is None else warnings)),
    )
    return {"metadata": metadata.model_dump(mode="json"), "parameters": list(entries)}


def _provider_terms(api: object) -> _ProviderTerms:
    """Give what a network says of its provider: its metadata model, or the `terms` of a standalone network.

    A standalone network whose terms depend on the request (the version of KOSTRA-DWD) is given as its terms.
    """
    from wetterdienst.model.metadata import ProviderTerms  # noqa: PLC0415

    if isinstance(api, ProviderTerms):
        # a frozen dataclass says what the protocol's attributes say, which the checker reads as writable
        return api  # ty: ignore[invalid-explicit-return]
    metadata = getattr(api, "metadata", None)
    # a standalone network has no `metadata` and declares its `terms`, which the checker cannot know of `object`
    return metadata if metadata is not None else api.terms  # ty: ignore[missing-attribute]


def _block_without_result(
    api: object,
    request: ResolvedRequest,
    *,
    stations: int,
    rows: int,
    data_updated_at: dt.datetime | None = None,
    calculated: str | None = None,
    image_note: str | None = None,
) -> ResponseMetadata:
    """Build the block of an answer that is made from no stations result: the provider's terms and the request.

    The date the source states for the data is the caller's to give, for an answer that has one (the warnings), and
    so are the `calculated` sentence of numbers calculated from the readings and the `image_note` of an image drawn
    from them.
    """
    return ResponseMetadata(
        api_version=API_VERSION,
        schema_version=SCHEMA_VERSION,
        retrieved_at=_retrieved_at(),
        **describe_provider(_provider_terms(api), data_updated_at, calculated=calculated, image_note=image_note),
        request=request,
        counts=Counts(stations=stations, rows=rows),
        crs=Crs(),
        warnings=recorded_warnings(),
    )


def issues_metadata(api: object, request: IssuesRequest, issues: Sequence[str]) -> ResponseMetadata:
    """Build the block of a list of the issue times of one station's forecast runs (`/api/issues`)."""
    return _block_without_result(
        api,
        ResolvedRequest(
            provider=request.provider.lower(),
            network=request.network.lower(),
            parameters=[],
            periods=[],
            start=None,
            end=None,
            stations=StationsSelected(filter=StationsFilter.BY_STATION_ID.value, count=1, ids=[request.station]),
        ),
        stations=1,
        rows=len(issues),
    )


def alerts_metadata(api: object, alerts: int, data_updated_at: dt.datetime | None = None) -> ResponseMetadata:
    """Build the block of the warnings of `dwd/alerts` (`/api/alerts`), which are about no stations.

    `data_updated_at` is the newest `sent` of the warnings of the whole snapshot, those for a place or not
    (`DwdWeatherAlertResult.data_updated_at`).
    """
    return _block_without_result(
        api,
        ResolvedRequest(
            provider="dwd", network="alerts", parameters=[], periods=[], start=None, end=None, stations=None
        ),
        stations=0,
        rows=alerts,
        data_updated_at=data_updated_at,
    )


def storm_cells_metadata(api: object, cells: int, data_updated_at: dt.datetime | None = None) -> ResponseMetadata:
    """Build the block of the thunderstorm cells of `dwd/storm_cells` (`/api/storm-cells`), which are about no stations.

    `data_updated_at` is when DWD wrote the file of the scan (`DwdStormCellsResult.data_updated_at`). The processing
    note names what is calculated and what is DWD's forecast.
    """
    from wetterdienst.provider.dwd.storm_cells.metadata import STORM_CELLS_NOTE  # noqa: PLC0415

    return _block_without_result(
        api,
        ResolvedRequest(
            provider="dwd", network="storm_cells", parameters=[], periods=[], start=None, end=None, stations=None
        ),
        stations=0,
        rows=cells,
        data_updated_at=data_updated_at,
        calculated=STORM_CELLS_NOTE,
    )


def kostra_metadata(result: DwdKostraResult) -> KostraMetadata:
    """Build the block of the KOSTRA-DWD statistics of a point (`/api/kostra`), which are about no stations.

    The provider's terms, the processing note and the `request` are those of the version the result is from
    (`DwdKostraResult.declaration`), and the date is when DWD wrote the newest file read (`data_updated_at`). The
    processing note says that the values are DWD's statistics of a grid cell, not readings.
    """
    from wetterdienst.provider.dwd.kostra import DwdKostraRequest  # noqa: PLC0415

    declared = result.declaration
    block = _block_without_result(
        DwdKostraRequest.terms_of(declared),
        ResolvedRequest(
            provider="dwd", network="kostra", parameters=[], periods=[], start=None, end=None, stations=None
        ),
        stations=0,
        rows=result.df.height,
        data_updated_at=result.data_updated_at,
        calculated=declared.note,
    )
    request = KostraRequestResolved(**block.request.model_dump(), version=declared.version, edition=declared.edition)
    return KostraMetadata.model_validate({**dict(block), "request": request})


def radar_metadata(frames: int, *, image: bool, data_updated_at: dt.datetime | None = None) -> ResponseMetadata:
    """Build the block of the frames of DWD's precipitation radar (`/api/radar/frames` and `/api/radar/frame`).

    The frames are about no stations: `frames` is the number of them in the list, one for an image. The note says what
    wetterdienst did to the composite, and `image` adds that the image is drawn from it.
    """
    from wetterdienst.provider.dwd.radar import DwdRadarValues  # noqa: PLC0415
    from wetterdienst.provider.dwd.radar.frames import RADAR_FRAMES_NOTE, RADAR_IMAGE_NOTE  # noqa: PLC0415

    return _block_without_result(
        DwdRadarValues,
        ResolvedRequest(
            provider="dwd", network="radar", parameters=["rv"], periods=[], start=None, end=None, stations=None
        ),
        stations=0,
        rows=frames,
        data_updated_at=data_updated_at,
        calculated=RADAR_FRAMES_NOTE,
        image_note=RADAR_IMAGE_NOTE if image else None,
    )


def station_ids_metadata(result: StationIdSearchResult) -> StationIdsMetadata:
    """Build the block of the search for a WMO, WIGOS or ICAO id (`/api/station-ids`), which holds several providers.

    Each provider with a station in the answer is named with its terms, and every network asked with the list it read.
    The warnings are the search's own (`result.warnings`: the networks it left out, and what the lists said of
    themselves) and those recorded for the response being served, which are the same where it began a record
    (`begin_response`), told once.
    """
    from wetterdienst.api import Wetterdienst  # noqa: PLC0415

    in_answer = list(dict.fromkeys(result.df.get_column("provider")))
    # a provider is what its networks say of it, and they agree (`tests/ui/test_providers.py` holds the registry to it)
    first_network = {name: next(iter(Wetterdienst.registry[name])) for name in in_answer}
    providers = []
    for name in in_answer:
        terms = Wetterdienst.resolve(name, first_network[name]).metadata
        providers.append(
            StationIdsProvider(
                provider=name,
                name_local=terms.name_local,
                name_english=terms.name_english,
                country=terms.country,
                copyright=terms.copyright,
                url=terms.url,
                license=cast("_License", terms.license.model_dump()) if terms.license else None,
                attribution=terms.attribution,
            )
        )
    searched = [
        StationIdsSearched(
            provider=network.provider,
            network=network.network,
            resolution=network.resolution,
            dataset=network.dataset,
            ids=list(network.ids),
            status=network.status,
            stations_with_ids=network.stations_with_ids,
            message=network.message,
        )
        for network in result.searched
    ]
    return StationIdsMetadata(
        api_version=API_VERSION,
        schema_version=SCHEMA_VERSION,
        retrieved_at=_retrieved_at(),
        producer=describe_producer(),
        processing_note=processing_note(calculated=STATION_IDS_NOTE),
        request=StationIdsRequestInfo(
            wmo_id=result.request["wmo_id"],
            wigos_id=result.request["wigos_id"],
            icao_id=result.request["icao_id"],
            provider=result.provider,
            network=result.network,
            also_searched=StationIdsAlsoSearched(
                wmo_id=result.also_searched["wmo_id"], wigos_id=result.also_searched["wigos_id"]
            ),
        ),
        counts=StationIdsCounts(
            stations=result.df.height,
            stations_matched=result.df.height if result.matched is None else result.matched,
            providers=len(providers),
            networks_searched=len(searched),
            networks_answered=sum(network.status == "searched" for network in searched),
        ),
        searched=searched,
        providers=providers,
        warnings=[*result.warnings, *(w for w in recorded_warnings() if w not in result.warnings)],
    )


def station_ids_headers(metadata: StationIdsMetadata) -> Mapping[str, str]:
    """Give the headers that say what the block of a search for an id says, for the CSV, which has no place for it."""
    headers = {
        "X-Wetterdienst-API-Version": metadata.api_version,
        "X-Wetterdienst-Schema-Version": metadata.schema_version,
        "X-Wetterdienst-Retrieved-At": metadata.retrieved_at,
        "X-Wetterdienst-Stations": str(metadata.counts.stations),
        "X-Wetterdienst-Stations-Matched": str(metadata.counts.stations_matched),
    }
    if metadata.providers:
        headers["X-Wetterdienst-Provider"] = _header_text(", ".join(p.name_english for p in metadata.providers))
        # as the headers of every other answer write them (the licence by its identifier or name, the credit line as the
        # provider states it), one entry for each provider in the order of `X-Wetterdienst-Provider`, an entry once
        licences = list(
            dict.fromkeys(_license_label(provider.license) for provider in metadata.providers if provider.license)
        )
        if licences:
            headers["X-Wetterdienst-License"] = _header_text(", ".join(licences))
            urls = dict.fromkeys(p.license["url"] for p in metadata.providers if p.license is not None)
            headers["Link"] = ", ".join(f'<{url}>; rel="license"' for url in urls)
        credits_ = list(dict.fromkeys(p.attribution for p in metadata.providers if p.attribution))
        if credits_:
            headers["X-Wetterdienst-Attribution"] = _header_text("; ".join(credits_))
    headers["X-Wetterdienst-Processing"] = _header_text(metadata.processing_note)
    if metadata.warnings:
        headers["X-Wetterdienst-Warnings"] = ", ".join(dict.fromkeys(w["code"] for w in metadata.warnings))
    # the note of a tool's answer that was cut (GH-4022): a CSV has no block to carry it
    if truncated := next((w["message"] for w in metadata.warnings if w["code"] == ANSWER_TRUNCATED), None):
        headers["X-Wetterdienst-Truncated"] = _header_text(truncated)
    return headers


def metadata_to_dict(metadata: ResponseMetadata) -> dict[str, Any]:
    """Write the block as the JSON of an answer has it: the heavy parts only where they were asked for."""
    exclude: dict[str, Any] = {
        name: True for name in (*_HEAVY, "search", "sources", "sources_complete") if getattr(metadata, name) is None
    }
    # only the answer of `stations` has it
    if metadata.counts.stations_matched is None:
        exclude["counts"] = {"stations_matched"}
    if metadata.request.timezone is None:
        exclude["request"] = {"timezone"}
    return metadata.model_dump(mode="json", exclude=exclude)


def _header_text(value: str) -> str:
    """Write a header value that may carry more than ASCII (an attribution) as percent-encoded UTF-8."""
    return quote(value, safe=" ,.:;/()-_@=+'!*&")


def _count_headers(counts: Counts) -> dict[str, str]:
    """Write the `counts` of a block as headers: the stations and the rows, and how many stations matched if it says."""
    headers = {"X-Wetterdienst-Stations": str(counts.stations)}
    if counts.stations_matched is not None:
        headers["X-Wetterdienst-Stations-Matched"] = str(counts.stations_matched)
    headers["X-Wetterdienst-Rows"] = str(counts.rows)
    return headers


def _elevation_headers(metadata: ResponseMetadata) -> dict[str, str]:
    """Write the elevation of an estimate (`interpolate`, `summarize`) as headers, as a CSV has no block (GH-4473)."""
    request = metadata.request
    if not isinstance(request, EstimateRequest):
        return {}
    headers = {}
    if request.elevation is not None:
        headers["X-Wetterdienst-Elevation"] = str(request.elevation)
    if request.elevation_corrected:
        headers["X-Wetterdienst-Elevation-Corrected"] = ",".join(request.elevation_corrected)
    return headers


def response_headers(
    metadata: ResponseMetadata, *, for_tool: bool = False, has_block: bool = True
) -> Mapping[str, str]:
    """Give the headers that say the same as the block, for the formats that have no body to put it in.

    Text that may carry more than ASCII is percent-encoded UTF-8, which a client reads back with
    `urllib.parse.unquote`. `Link` points at the licence, as RFC 8288's `license` relation does.

    `for_tool` is an MCP tool's request, whose headers are read in process and never sent: the note of an answer in part
    is whole there, where over HTTP it is cut (`has_block` says whether the answer has the block that has it whole).
    """
    provider = metadata.provider
    headers = {
        "X-Wetterdienst-API-Version": metadata.api_version,
        "X-Wetterdienst-Schema-Version": metadata.schema_version,
        "X-Wetterdienst-Retrieved-At": metadata.retrieved_at,
        "X-Wetterdienst-Provider": _header_text(provider["name_english"]),
        **_count_headers(metadata.counts),
    }
    if metadata.data_updated_at is not None:
        headers["X-Wetterdienst-Data-Updated-At"] = metadata.data_updated_at
    if metadata.search is not None:
        # a CSV has no block: what the row options searched goes into three headers, its series stay in JSON
        totals = metadata.search.totals
        headers["X-Wetterdienst-Values-Searched"] = str(totals.searched)
        if totals.expected is not None:
            headers["X-Wetterdienst-Values-Expected"] = str(totals.expected)
        if isinstance(totals, StatisticsTotals):
            headers["X-Wetterdienst-Groups-Matched"] = str(totals.groups_matched)
        else:
            headers["X-Wetterdienst-Rows-Matched"] = str(totals.matched)
    if (license_ := provider["license"]) is not None:
        headers["X-Wetterdienst-License"] = _header_text(_license_label(license_))
        headers["Link"] = f'<{license_["url"]}>; rel="license"'
    if provider["attribution"]:
        headers["X-Wetterdienst-Attribution"] = _header_text(provider["attribution"])
    headers["X-Wetterdienst-Processing"] = _header_text(metadata.processing_note)
    if metadata.warnings:
        headers["X-Wetterdienst-Warnings"] = ", ".join(dict.fromkeys(w["code"] for w in metadata.warnings))
    return headers | _note_headers(metadata, for_tool=for_tool, has_block=has_block) | _elevation_headers(metadata)


def _note_headers(metadata: ResponseMetadata, *, for_tool: bool, has_block: bool) -> dict[str, str]:
    """Write the notes of an answer that a CSV has no block to carry, and a client that reads no body finds here.

    The note of a tool's answer that was cut (GH-4022), of a forecast answer that starts at now (GH-4025) and of a
    request that ran out of time and is answered with the stations it read, which names the next ask (GH-4676).
    """
    headers = {}
    for code, name in (
        (ANSWER_TRUNCATED, "X-Wetterdienst-Truncated"),
        (FORECAST_FROM_NOW, "X-Wetterdienst-Forecast-From-Now"),
        (TIMEOUT_PARTIAL, "X-Wetterdienst-Timeout-Partial"),
    ):
        if warning := next((w for w in metadata.warnings if w["code"] == code), None):
            note = warning["message"]
            if code == TIMEOUT_PARTIAL:
                # the stations to ask next can be 200: the header names the first and says where the rest is
                note = note if for_tool else header_note(note, warning.get("stations") or [], has_block=has_block)
            headers[name] = _header_text(note)
    return headers


def catalogue_headers(metadata: CatalogueMetadata | CoverageMetadata | GlossaryMetadata) -> Mapping[str, str]:
    """Give the headers that say the same as the block of an answer about the library, for a client that reads none.

    The listing of the providers, the coverage of a network and the glossary have a block of this kind (GH-4890).
    """
    headers = {
        "X-Wetterdienst-API-Version": metadata.api_version,
        "X-Wetterdienst-Schema-Version": metadata.schema_version,
        "X-Wetterdienst-Retrieved-At": metadata.retrieved_at,
    }
    if metadata.warnings:
        headers["X-Wetterdienst-Warnings"] = ", ".join(dict.fromkeys(w["code"] for w in metadata.warnings))
    return headers


def _license_label(license_: _License) -> str:
    """Name a licence by its SPDX identifier where it has one, else by its name."""
    return license_["spdx_id"] or license_["name"]
