# Copyright (c) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Metadata models for a provider."""

from __future__ import annotations

import difflib
import logging
import re
from collections.abc import Callable, Iterable
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Annotated, Any, Literal, NamedTuple, NotRequired, TypeVar, cast

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SerializerFunctionWrapHandler,
    SkipValidation,
    field_validator,
    model_serializer,
    model_validator,
    with_config,
)
from pydantic.json_schema import SkipJsonSchema  # noqa: TC002, needed at runtime by pydantic
from pydantic_extra_types.timezone_name import (
    TimeZoneName,  # noqa: TC002, needs to stay here for pydantic model to work
)

# not `typing.TypedDict`: pydantic refuses that as a response model on Python below 3.12 (GH-2090)
from typing_extensions import TypedDict

from wetterdienst.exceptions import InvalidEnumerationError, InvalidParameterError
from wetterdienst.metadata.aliases import find_alias, use_alias
from wetterdienst.metadata.parameter_table import PARAMETERS, Aggregation
from wetterdienst.metadata.period import Period  # noqa: TC001, needs to stay here for pydantic model to work
from wetterdienst.metadata.renamed import RENAMED_PARAMETERS, RENAMED_PARAMETERS_IN_DATASET, RENAMED_RESOLUTIONS
from wetterdienst.metadata.resolution import Resolution
from wetterdienst.metadata.unit_type import UnitType  # noqa: TC001, needs to stay here for the TypedDicts to work

if TYPE_CHECKING:
    from collections.abc import Iterator

    from pydantic_core.core_schema import ValidationInfo

    from wetterdienst.model.request import _PARAMETER_TYPE

log = logging.getLogger(__name__)

POSSIBLE_SEPARATORS = ("/", ".", ":")

# for any provider that does not publish their data under a dedicated dataset name
DATASET_NAME_DEFAULT = "data"

# how close a typo has to be before it is offered as "did you mean"
_SUGGESTION_CUTOFF = 0.6

_EXPECTED_PARAMETER = (
    "a 'resolution/dataset' or 'resolution/dataset/parameter' string, a tuple of its parts, "
    "a DatasetModel or a ParameterModel"
)


#: what the data of a timeseries network is: measured (`observation`), forecast, or computed from
#: measurements (`derived`). A timeseries network has stations, values and a metadata model.
TimeseriesKind = Literal["observation", "forecast", "derived"]

#: what a network in the registry is: a timeseries network of one of the `TimeseriesKind`s, or a standalone one,
#: which has its own request class and result and no stations or values to request (the radar products and the
#: warnings of `dwd`). Which one decides where a network can be requested: see `Wetterdienst.discover()`.
NetworkKind = Literal["observation", "forecast", "derived", "radar", "alerts", "storm_cells"]

#: the continents a network can have stations on (Europe and Asia are two, as the station lists treat them)
Continent = Literal["africa", "antarctica", "asia", "europe", "north_america", "oceania", "south_america"]

#: how far a network reaches: `global` (stations on at least five continents), `national` (one country, with its
#: territories) or `regional` (everything between: one or several countries or continents); see `Extent`
ExtentScope = Literal["global", "national", "regional"]

#: where a timestamp sits in the interval of its row: `instant` (when the value was observed), `start`, `end` or
#: `middle` (the start, end or middle of the interval; for a date stamp, the interval begins or ends on that date).
#: What the value is, a reading or an aggregate, is its `aggregation`. Not stated is None, never one of these, and a
#: dataset whose parameters differ declares None and a value on each parameter (`ParameterModel.timestamp_position`).
#: The pages of `docs/data/time_reference/` keep the evidence and `tests/test_docs.py` holds the two together (GH-3134).
TimestampPosition = Literal["instant", "start", "end", "middle"]

#: one line per member, written once: the docs build renders them into the table of `docs/data/parameters.md`
#: (`docs/_gen/parameter_glossary.py`), and `tests/ui/test_aggregation_surfaces.py` holds the keys to
#: `TimestampPosition`. The two read the dict; the descriptions of the fields in the answers are short and say the same
TIMESTAMP_POSITION_DEFINITIONS: dict[TimestampPosition, str] = {
    "instant": "The timestamp is when the value was observed.",
    "start": (
        "The timestamp is the start of the row's interval. What the value is is its `aggregation`; when a single "
        "reading in the interval was taken, its description states. A stamp the library builds itself (the first day "
        "of a month, a year or a reference year) is `start`."
    ),
    "end": (
        "The timestamp is the end of the row's interval. What the value is is its `aggregation`; when a single "
        "reading in the interval was taken, its description states."
    ),
    "middle": (
        "The timestamp is the middle of the row's interval. What the value is is its `aggregation`; when a single "
        "reading in the interval was taken, its description states."
    ),
}

#: the box of the Earth, `[west, south, east, north]`, which the bbox of a global network is
WORLD_BBOX = (-180.0, -90.0, 180.0, 90.0)


# what a member of the extent says, in the schema of `/api/coverage` and `/api/providers` alike
_SCOPE = (
    "How far the network reaches: `global` (stations on at least five continents), `national` (one country, with its "
    "territories) or `regional` (everything between: one or several countries or continents)."
)
_CONTINENTS = (
    "The continents the network is meant to serve, as the provider's own areas say: descriptive, so that a few "
    "outlying territories may be named or left out. `bbox` and the station lists are the exact answer."
)
_COUNTRIES = (
    "ISO 3166-1 alpha-2 codes of the countries a `regional` network is bound to, where that list is short and exact. "
    "Left out of an answer where empty, and for `national`: the country is the `country_code` of the provider."
)
_BBOX = (
    "`[west, south, east, north]` in degrees, around every station of the network (the Earth for `global`). It does "
    "not cross the antimeridian: a network with stations on both sides of it has the wide box."
)


# What `Wetterdienst.discover()` and `TimeseriesRequest.discover()` answer, and the REST API's
# `/api/coverage` describes: the tests check a real answer of every provider against these, and
# `extra="forbid"` makes a key added there fail.
@with_config(ConfigDict(extra="forbid"))
class CoverageNetwork(TypedDict):
    """A network in the list of every provider and its networks.

    Whether the credentials are accepted is not in it: that takes a request to the provider, which a list of
    every provider does not make, and `/api/auth` answers it for one network (GH-2564, GH-2641).
    """

    # a network that cannot be imported on this server is not listed at all (GH-2801)
    name_short: str
    country: str
    # `observation`, `forecast` and `derived` are the timeseries networks, which have stations and values; `radar`
    # `alerts` and `storm_cells` are standalone, and the endpoints of the timeseries refuse them with a 404
    kind: NetworkKind
    # how far the network reaches, not where its provider is: this list is kept short, so it has the scope only, and the
    # full extent is in `/api/providers` and, for each dataset, in the coverage of one network (GH-3456)
    scope: ExtentScope
    url: str
    auth: bool
    configured: bool
    date_required: bool


@with_config(ConfigDict(extra="forbid"))
class ExtentDict(TypedDict):
    """`Extent` as `Wetterdienst.discover()` and `TimeseriesRequest.discover()` give it: a plain dict, as JSON has it.

    `country_codes` is left out where there are none and for a national network, and a whole degree has no `.0`
    (`Extent.model_dump(mode="json")`). The REST API describes the same member by `Extent`, in its own types.
    """

    scope: ExtentScope
    continents: list[Continent]
    country_codes: NotRequired[list[str]]
    bbox: list[float]


@with_config(ConfigDict(extra="forbid"))
class CoverageParameter(TypedDict):
    """A parameter of a dataset, with the unit its values come back in and, where it differs, the provider's.

    `unit` is the unit of the values for a caller who passes no options: the target of the `unit_type`, the one
    `glossary` gives (`degree_celsius` for a temperature, `percent` for a percentage), under the
    environment's `unit_targets` and `convert_units`. A `unit_targets` a caller passes to `values` is not
    followed: `coverage` takes no options. `unit_source` is the unit the provider publishes the parameter in
    (`degree_kelvin`, `one_eighth`), which the values come in with `convert_units` off. Absent: the same as `unit`.
    """

    name: str
    name_original: str
    unit_type: UnitType
    unit: str
    unit_source: NotRequired[
        Annotated[
            str,
            Field(
                description="The unit the provider publishes the parameter in, which the values come in with "
                "`convert_units` off. Absent: the same as `unit`.",
            ),
        ]
    ]
    description: str | None
    aggregation: Annotated[
        Aggregation | None,
        Field(
            description="What the value is relative to its interval: the name's, else the provider's declaration "
            "where the source states it (`mean`, `max`, `sum`, ...; `instant` is a single reading). Null: not "
            "stated, which is not a reading.",
        ),
    ]
    timestamp_position: Annotated[
        TimestampPosition | None,
        Field(
            description="Where the timestamp sits in the row's interval: `instant` (when the value was observed), "
            "`start`, `end` or `middle` of it. Null: not stated.",
        ),
    ]
    # `dwd/dmo` only: the lead times whose run carries the parameter, `short` before `long`
    lead_times: NotRequired[list[Literal["short", "long"]]]


@with_config(ConfigDict(extra="forbid"))
class CoverageDataset(TypedDict):
    """A dataset of a resolution."""

    description: str | None
    parameters: list[CoverageParameter]
    # where the stations of the dataset are (GH-3456): its own where they are fewer than its network's (`dwd/dmo`
    # `icon_eu`), else the network's
    extent: ExtentDict


@with_config(ConfigDict(extra="forbid"))
class CoverageResolution(TypedDict):
    """A resolution of a network."""

    description: str | None
    datasets: dict[str, CoverageDataset]


# any of the three models that carry a canonical and a source name and are looked up by either
_NamedModel = TypeVar("_NamedModel", "ResolutionModel", "DatasetModel", "ParameterModel")


def _names(model: _NamedModel) -> tuple[str, ...]:
    """All lowercase names a model may be addressed by.

    That is the canonical name and the source's own name, plus for a resolution the name of the
    ``Resolution`` enum member ("minute_1" next to "1_minute"), which is what a user reading the
    enum rather than the docs is likely to type.
    """
    names = (model.name.lower(), model.name_original.lower())
    if isinstance(model, ResolutionModel):
        return (*names, model.value.name.lower())
    return names


def _find(models: Iterable[_NamedModel], item: str) -> _NamedModel | None:
    """Find a model by any of its names, case-insensitively, or return None."""
    item_search = item.strip().lower()
    for model in models:
        if item_search in _names(model):
            return model
    return None


# a `_mean_` temperature of a reading, not of an extreme: `temperature_air_mean_2m`,
# `temperature_soil_mean_0_05m`, `temperature_surface_mean`, `error_absolute_temperature_air_mean_2m`.
# `temperature_air_max_2m_mean` (the mean of the daily maxima) is none: no spot name succeeds it
_MEAN_OF_A_READING = re.compile(r"^((?:error_absolute_)?temperature_[a-z_]+?)_mean((?:_\d+(?:_\d+)?m)?)$")


# the resolutions from which a source that says nothing about the statistic keeps the `_mean_` name
_COARSE_RESOLUTIONS = frozenset({"daily", "monthly", "annual"})


def _spot_name(name: str) -> str | None:
    """Name the reading at one moment that a sub-daily `_mean_` temperature became, or None.

    A sub-daily temperature whose source states no mean is named `temperature_air_2m`, no longer
    `temperature_air_mean_2m` (GH-2651, GH-2657). Which datasets that moved is not declared
    anywhere, so the caller keeps the candidate only where the dataset has it.
    """
    match = _MEAN_OF_A_READING.match(name)
    return f"{match.group(1)}{match.group(2)}" if match else None


def _renamed_hint(item: str, canonical: Iterable[str], dataset: DatasetModel | None) -> str:
    """Name what a parameter the dataset does not have is called there, or return nothing (see `_renamed_to`)."""
    renamed = _renamed_to(item, canonical, dataset)
    return renamed[1] if renamed else ""


def _renamed_to(item: str, canonical: Iterable[str], dataset: DatasetModel | None) -> tuple[str, str] | None:
    """Name what a parameter the dataset does not have is called there: the new name and the sentence, or None.

    Looked up in this order, and only where the dataset has the name offered, so that the hint
    never sends a caller to a parameter that is not there:

    1. the rename declared for this dataset (`RENAMED_PARAMETERS_IN_DATASET`), for a name another
       dataset of the provider still has: `wind_speed` is `wind_speed_mean_last_10min` in
       `hourly/data` but stays `wind_speed` in `daily/data`;
    2. the rename for 1.0 that holds everywhere (`RENAMED_PARAMETERS`), followed once through the
       rename declared for this dataset where the dataset lacks its target: a misspelling of before
       0.139.0 (`soil_moisture_gras_sand_00cm_60cm`) is renamed to the daily name
       (`soil_moisture_grass_sand_00cm_60cm`), which `monthly/soil` has as a mean (GH-3276);
    3. the spot name of a sub-daily `_mean_` temperature, which no table lists since the move
       covers the sub-daily temperatures of most providers (GH-2673).

    The first two say "renamed", the third does not: a dataset that never had the `_mean_` name was
    not renamed, but is the one place the caller means. What none of them can name is a guess for
    the caller to weigh, which is the difflib one in the message.
    """
    # canonical names only: a source's own name may resolve to another parameter (Frost's `wind_speed`)
    names = set(canonical)
    in_dataset: dict[str, str] = {}
    if dataset is not None and dataset.resolution is not None:
        resolution = dataset.resolution
        in_dataset = (
            RENAMED_PARAMETERS_IN_DATASET.get(resolution.metadata_name, {}).get((resolution.name, dataset.name)) or {}
        )
        new = in_dataset.get(item)
        if new in names:
            return new, f" It was renamed to '{new}' in this dataset."
    new = RENAMED_PARAMETERS.get(item)
    if new in names:
        # a name this dataset had, renamed for 1.0: say so rather than guess at a near spelling
        return new, f" It was renamed to '{new}'."
    # the name it was renamed to everywhere is one the dataset lacks and renamed again: follow it once
    new = in_dataset.get(new) if new else None
    if new in names:
        return new, f" It was renamed to '{new}'."
    spot = _spot_name(item)
    # a daily or coarser `_mean_` is a mean of the interval where the source says so, not a renamed one
    coarse = dataset is not None and dataset.resolution is not None and dataset.resolution.name in _COARSE_RESOLUTIONS
    if spot in names and not coarse:
        return spot, f" It is named '{spot}' here, a reading at one moment, not a mean."
    return None


# the leading tokens of a parameter name that say which quantity it is: `temperature_dew`
# (`temperature_dew_point_mean_2m`), `wind_gust` (`wind_gust_max`). `error_absolute_` is no quantity
# but says the name is the error of one, so the tokens after it are the quantity and the prefix must agree
_QUANTITY_TOKENS = 2
_ERROR_PREFIX = ("error", "absolute")
# how close two such tokens have to be to count as one spelled wrongly ("sped", "realtive")
_TOKEN_CUTOFF = 0.75
# the token that makes a name the gust of a quantity, whatever the quantity tokens before it: `wind_direction_gust_max`
# is the direction of the gust, `wind_direction_mean_last_10min` that of the mean wind (GH-3009)
_GUST_TOKEN = "gust"  # noqa: S105


def _same_token(a: str, b: str) -> bool:
    """Say whether two name tokens are one, up to a misspelling."""
    return a == b or difflib.SequenceMatcher(None, a, b).ratio() >= _TOKEN_CUTOFF


def _split_error_prefix(name: str) -> tuple[bool, list[str]]:
    """Return whether `name` is the error of a quantity (even misspelled), and its tokens after the prefix."""
    tokens = name.split("_")
    if len(tokens) > len(_ERROR_PREFIX) and all(_same_token(a, b) for a, b in zip(tokens, _ERROR_PREFIX, strict=False)):
        return True, tokens[len(_ERROR_PREFIX) :]
    return False, tokens


def _keeps_the_quantity(item: str, candidate: str, *, strict: bool = False) -> bool:
    """Say whether `candidate` leads with the same quantity as `item`, up to a misspelled token.

    The difflib guess is made over the whole name, and a long name that differs in its first tokens
    can still be the closest: `temperature_dew_point_mean_2m` is nearer to `temperature_air_mean_2m`
    than to anything else a dataset without the dew point holds, and the air temperature is no dew
    point (GH-2924). So a guess is offered only where the tokens that name the quantity agree. What
    follows them, the statistic and the level, is not compared: `temperature_air_max_0_05m` may still
    be answered with the minimum. The gust is the exception: it is compared wherever it stands, as the direction
    of a gust is no direction of the wind (GH-3009).

    A name of one token (`rsk`, a source's own code, or `pressure`) has no quantity tokens to compare, and a missing
    underscore (`windspeed`) is a typo of the whole name, not of a token.

    A `strict` check, which orders the names of a message, does not let a name of one token (`visibility`) pass for
    any quantity: it must be the leading token of the other name, or what the other name starts with without its
    underscores (GH-4466). The lenient one gates a hint, which is a guess the caller weighs.
    """
    if item.replace("_", "") == candidate.replace("_", ""):
        return True
    item_error, item_tokens = _split_error_prefix(item)
    candidate_error, candidate_tokens = _split_error_prefix(candidate)
    if item_error != candidate_error:
        return False
    if len(item_tokens) == 1 or len(candidate_tokens) == 1:
        if not strict:
            return True
        single, other = (item_tokens, candidate_tokens) if len(item_tokens) == 1 else (candidate_tokens, item_tokens)
        return _same_token(single[0], other[0]) or "".join(other).startswith(single[0])
    leading = zip(item_tokens[:_QUANTITY_TOKENS], candidate_tokens[:_QUANTITY_TOKENS], strict=False)
    if not all(_same_token(a, b) for a, b in leading):
        return False
    # the quantity tokens agree (`wind_direction`), but the direction of a gust is not that of the mean wind
    return _names_a_gust(item_tokens) == _names_a_gust(candidate_tokens)


def _names_a_gust(tokens: list[str]) -> bool:
    """Say whether a name is the gust of a quantity, up to a misspelled token."""
    return any(_same_token(token, _GUST_TOKEN) for token in tokens)


# the statistic words a name can state: `mean(relative_humidity P1D)` (Frost's codes write one as a function), `x_max`
_STATISTIC_WORDS = frozenset({"min", "max", "mean", "sum"})
_STATISTIC_CALL = re.compile(r"^(min|max|mean|sum)\(")


def _is_statistic_word(words: list[str], index: int) -> bool:
    """Say whether a word of a name is a statistic: not the `min` of `10_min`, which is minutes (GH-4578)."""
    word = words[index]
    return word in _STATISTIC_WORDS and not (word == "min" and index > 0 and words[index - 1].isdigit())


def _statistic_words(text: str) -> set[str]:
    """Give the statistic words of a name or a source code (`mean(x P1D)` has `mean`, `wind_speed_10_min` none)."""
    words = _words(text)
    return {word for index, word in enumerate(words) if _is_statistic_word(words, index)}


def _stated_statistic(item: str) -> str | None:
    """Return the statistic a name states, or None.

    It is a leading `min(`, `max(`, `mean(` or `sum(`, or a last token `min`, `max`, `mean` or `sum` (`x_max`). Only
    these are read, and a misspelling of one is none (`maxx`): a name that states nothing is held to nothing, as
    before. A `min` after a number is minutes (`wind_speed_10_min`, `10min`), not the minimum. Frost's codes write the
    statistic as a function, so `min(relative` was no statistic word to the matcher and a name of the minimum was
    answered with the mean (GH-4578).
    """
    call = _STATISTIC_CALL.match(item)
    if call:
        return call.group(1)
    tokens = item.split("_")
    return tokens[-1] if _is_statistic_word(tokens, len(tokens) - 1) else None


def _words(text: str) -> list[str]:
    """Split a name or a source code into its words (`10min` is one, `mean(x P1D)` is `mean`, `x`, `p1d`)."""
    return re.findall(r"[a-z0-9]+", text)


def _carries_the_statistic(model: _NamedModel, statistic: str) -> bool:
    """Say whether a parameter is the statistic: a word of its name or its source code, or its declared aggregation.

    `precipitation_amount` has no such word, and is a sum by its aggregation (and by its Frost code
    `sum(precipitation_amount P1D)`); `temperature_air_2m` is a reading, no statistic, so no name that states one is
    answered with it. A stated mean is also carried by a parameter that declares no aggregation and has no statistic
    word (`wind_speed`): a source that does not say what its value is may well give the mean, and main's
    hint stays for it. A stated minimum, maximum or sum is not carried by one.
    """
    words = {word for name in _names(model) for word in _statistic_words(name)}
    aggregation = getattr(model, "effective_aggregation", None)
    return statistic in words or aggregation == statistic or (statistic == "mean" and aggregation is None and not words)


def _without_statistics(model: _NamedModel) -> str:
    """Write a parameter's name without its statistic words: `temperature_air_min_2m` is `temperature_air_2m`."""
    tokens = model.name.lower().split("_")
    return "_".join(token for index, token in enumerate(tokens) if not _is_statistic_word(tokens, index))


def _closest_name(kind: str, item: str, models: list[_NamedModel], candidates: list[str]) -> list[str]:
    """Give the candidate that is the hint by spelling, or none: held to the statistic that the name states (GH-4578).

    The closest candidate is the base's, as it was. Where the name states a statistic and that candidate is another,
    the hint is the same parameter with the statistic stated (`max(air_temperature` is not answered with
    `temperature_air_min_2m` but with `temperature_air_max_2m`), or none. The same parameter is the one whose name
    differs from the first guess only in its statistic words; a name that states two statistics
    (`temperature_air_mean_daily_max`) is not guessed at, and a parameter with no such twin (`precipitation_amount`
    for `precip_quantity_max`) is no hint.
    """
    close = difflib.get_close_matches(item, candidates, n=1, cutoff=_SUGGESTION_CUTOFF)
    statistic = _stated_statistic(item) if kind == "parameters" else None
    if statistic is None or not close:
        return close
    owner = {name: model for model in models for name in _names(model)}
    if _carries_the_statistic(owner[close[0]], statistic):
        return close
    if len(_statistic_words(item)) != 1:
        return []
    twins = [
        candidate
        for candidate in candidates
        if _carries_the_statistic(owner[candidate], statistic)
        and _without_statistics(owner[candidate]) == _without_statistics(owner[close[0]])
    ]
    return difflib.get_close_matches(item, twins, n=1, cutoff=_SUGGESTION_CUTOFF)


# What the error of an unknown name spends on the names it offers (GH-4466). Its readers are people and models, and
# fastmcp cuts a tool error's text at 1,000 characters, so a dataset of 210 parameters (`noaa/ghcn`: 8,148
# characters) cannot list them all: the closest come first, then how many there are and where the rest is. A list whose
# entries (each as written: a name, and its source code in brackets) take at most `_NAMES_BUDGET` characters, with
# 2 for each separator, is listed whole, closest first; else the closest `_NAMES_SHOWN` that fit are. The header of the
# list and the count after a cut one are not counted.
_NAMES_SHOWN = 10
_NAMES_BUDGET = 400
#: the longest text an unknown name is held to (the cut of a tool error): the test measures every network against it
UNKNOWN_NAME_LIMIT = 1000
# the whole corrected strings a hint offers at most
_HINTS_SHOWN = 2
# what `TimeseriesRequest` adds to the problems of a request that has other parameters that resolve
_ON_UNKNOWN_HINT_LENGTH = 65
# what the names of each problem may take where those of a request of several unknown names do not fit, tried in turn
_FIT_BUDGETS = (350, 300, 250, 200)
# the closest names and the hints of the unknown names of a request that is being fitted, which do not depend on the
# characters the names may take: every step of `_fit_problems` writes the same ones again, and ranking them is what
# takes the time (difflib, for each name in turn)
_RANKINGS: ContextVar[dict[tuple, tuple[str, list[Any], str, str]] | None] = ContextVar("_RANKINGS", default=None)
# where the names are, said once at the end of the problems of a request of several unknown names
_COVERAGE_TAIL = "`coverage` lists all the names"


#: said once in the header of a list that has an entry with a source code, as `Available parameters (...): name (code)`
_CODE_HEADER = "(source code in brackets)"


def _label(model: _NamedModel) -> str:
    """Write a model as it is listed: its name, and for a parameter or a resolution the source's own in brackets.

    A dataset is listed by its name alone: its source name is a path (`climate_indices/kl`) that reads as part of it.
    The source's name is never joined to the name by a slash (`temperature_air_2m/tt_tu`): parameters are written
    `resolution/dataset/parameter`, and a model read the pair as a path (GH-4547). What the brackets are is said once,
    in the header of the list (`_CODE_HEADER`), not by every entry.
    """
    if isinstance(model, DatasetModel):
        return model.name
    return f"{model.name} ({model.name_original})" if model.name != model.name_original else model.name


def _closeness(item: str, model: _NamedModel) -> float:
    """Say how close a name is to a model's, by either of its names, from 0 to 1.

    Compared as `difflib.get_close_matches` does (the candidate first), whose answer the hint is, so that the closest
    name is always the first of the names that follow it.
    """
    return max(difflib.SequenceMatcher(None, name, item).ratio() for name in _names(model))


def _ranked(item: str, models: list[_NamedModel], bucket: Callable[[_NamedModel], int]) -> list[_NamedModel]:
    """Order models closest first: by `bucket` (lower is nearer), then by similarity, then by name, to be stable."""
    return sorted(models, key=lambda model: (bucket(model), -round(_closeness(item, model), 6), model.name))


def _names_text(kind: str, ranked: list[_NamedModel], budget: int, form: str = "", *, closest: bool = True) -> str:
    """List the names of a not-found message, closest first, within `budget` characters, none for a `budget` of 0.

    Whole as `Available <kind>: ...` where they fit, else the closest ones and how many there are in all, with where
    they are listed: `coverage` is a command, a route and a tool on every surface. A list with an entry that has a
    source code says in its header what the brackets are (`Available parameters (source code in brackets): ...`); the
    header is not counted in the budget, as it was not before. `form` is what to write in front of a name to make it a
    request (`daily/data/`, `_one_dataset_prefix`): it is said before the list, once, and not by every entry. A list
    that is not ranked by a name (`closest` off) is `Available` also where it is cut.
    """
    if budget <= 0:
        return ""
    labels = [_label(model) for model in ranked]
    said = f" Write '{form}<name>'." if form else ""
    total = len(labels)

    def header(listed: list[str], word: str) -> str:
        coded = any(" (" in label for label in listed)
        return f"{said} {word} {kind}{f' {_CODE_HEADER}' if coded else ''}:"

    if sum(len(label) + 2 for label in labels) <= budget:
        return f"{header(labels, 'Available')} {', '.join(labels)}"
    shown: list[str] = []
    used = 0
    for label in labels[:_NAMES_SHOWN]:
        if shown and used + len(label) + 2 > budget:
            break
        shown.append(label)
        used += len(label) + 2
    word = "Closest" if closest else "Available"
    return f"{header(shown, word)} {', '.join(shown)} ({total} in all; `coverage` lists them all)"


def _whole_strings(item: str, datasets: Iterable[DatasetModel], parameter: str) -> list[tuple[DatasetModel, str]]:
    """Write `resolution/dataset/parameter` for each of `datasets` that has the parameter, closest dataset first.

    The name a caller took from another provider's form (`daily/climate_summary/temperature_air_mean_2m` at SMHI,
    whose one dataset is `data`) is the right parameter in the wrong dataset, and the whole string is what to write
    instead (GH-4466). The parameter is looked up by either of its names and without the aliases, which tell the
    caller they were used; a quality flag cannot be requested, so it is no answer. Where no dataset has it by that
    name, the datasets that have it under another are offered with that one: a name renamed for 1.0, or the reading
    at one moment that a sub-daily `_mean_` became (`_renamed_to`, which words the rename of a dataset itself).
    """
    datasets = [dataset for dataset in datasets if dataset.resolution is not None]
    found_in: dict[int, tuple[DatasetModel, str]] = {}
    for dataset in datasets:
        found = _find(dataset.parameters, parameter)
        if found is not None and not is_quality_flag(found):
            found_in[id(dataset)] = (dataset, found.name)
    if not found_in:
        for dataset in datasets:
            renamed = _renamed_to(parameter, {offered.name.lower() for offered in dataset}, dataset)
            if renamed is not None:
                found_in[id(dataset)] = (dataset, renamed[0])
    order = _ranked(item, [dataset for dataset, _ in found_in.values()], lambda _model: 0)
    return [
        (dataset, f"{dataset.resolution.name}/{dataset.name}/{found_in[id(dataset)][1]}")
        for dataset in order
        if isinstance(dataset, DatasetModel)
    ]


def _of_other_resolutions(
    item: str, parameter: str | None, elsewhere: Iterable[ResolutionModel]
) -> tuple[str, list[tuple[DatasetModel, str]]]:
    """Say which of the resolutions `elsewhere` have a dataset named `item`, and write its strings for `parameter`.

    The sentence is empty where none has it, and names the dataset as the metadata does, with what was written where
    that is another name (the source's: `air_temperature` is `temperature_air`), so that it agrees with the strings and
    the list of names; the strings are those of the datasets that have the parameter (GH-4481).
    """
    found = [(resolution, _find(resolution.datasets, item)) for resolution in elsewhere]
    of_other = [(resolution, dataset) for resolution, dataset in found if isinstance(dataset, DatasetModel)]
    if not of_other:
        return "", []
    names = [resolution.name for resolution, _ in of_other]
    listed = f"{', '.join(names[:-1])} and {names[-1]}" if len(names) > 1 else names[0]
    whole = _whole_strings(item, [dataset for _, dataset in of_other], parameter.strip().lower()) if parameter else []
    name = of_other[0][1].name
    written = f" (written '{item}')" if item != name.lower() else ""
    return f" '{name}'{written} is a dataset of {listed}.", whole


def _said_of_other_resolutions(
    sentence: str, strings: list[tuple[DatasetModel, str]], room: int, *, has_hint: bool = False
) -> str:
    """Write the sentence of `_of_other_resolutions` and, in the `room` the hint has left, the strings of the dataset.

    They follow a hint that is already there (the spelling of this resolution, or its whole strings) as what is
    written in the other resolutions; where there is none they are the hint.
    """
    offered = " or ".join(f"'{text}'" for _, text in strings[: max(room, 0)])
    if not sentence or not offered:
        return sentence
    return f"{sentence} There: {offered}." if has_hint else f"{sentence} Did you mean {offered}?"


def _one_dataset_prefix(kind: str, dataset: DatasetModel | None) -> str:
    """Write `resolution/dataset/` of a parameter's dataset where its resolution has no other dataset, else nothing.

    At such a resolution (Geosphere's `daily/data`, SMHI's) the dataset of a request is no choice, so
    what a caller gets wrong is the parameter, and what it needs to write is the whole string: a model that is told
    `precipitation_amount` writes `precipitation_amount`, a name that is no request, and goes to `coverage` (GH-4575).
    A resolution of several datasets keeps the bare name: the caller has to choose the dataset.
    """
    if kind != "parameters" or dataset is None or dataset.resolution is None:
        return ""
    if len(dataset.resolution.datasets) != 1:
        return ""
    return f"{dataset.resolution.name}/{dataset.name}/"


def _write_after_rename(named: re.Match[str] | None, prefix: str) -> str:
    """Say what to write for the name a rename gives, in the whole form of a resolution of one dataset, else nothing."""
    return f" Write '{prefix}{named.group(1)}'." if prefix and named else ""


def _written_whole(name: str, models: list[_NamedModel], prefix: str) -> str:
    """Write a name the spelling hint offers as the whole string to write, where the dataset is no choice (`prefix`).

    The name is the parameter's own or its source's code; the whole string is that of the parameter either names,
    so what is hinted is as before, in the form a request takes (GH-4575).
    """
    if not prefix:
        return name
    own = next((model.name for model in models if name in _names(model)), name)
    return f"{prefix}{own}"


def _suggestion_and_ranking(
    kind: str,
    item: str,
    models: Iterable[_NamedModel],
    *,
    dataset: DatasetModel | None = None,
    parameter: str | None = None,
    hints: int = _HINTS_SHOWN,
    elsewhere: Iterable[ResolutionModel] = (),
) -> tuple[str, list[_NamedModel]]:
    """Write what follows the name in the message of a name that no model matched: a hint, and the names ranked.

    The hint names a close match where there is one, because the common failure is a typo or a name taken
    from another provider, and the list of names alone leaves the user to spot the difference themselves.
    Looked up in this order:

    1. a parameter that is called something else in this dataset is answered with its name there, not a guess
       (`_renamed_hint`; `dataset` is the one a parameter was looked up in);
    2. the whole string of the parameter where another dataset of the resolution has it, by this name or the one it
       was renamed to there (`_whole_strings`): for a dataset that is not found, the `parameter` that went with it,
       or the name itself where it is the parameter written in the place of the dataset (`daily/temperature_air_2m`);
       for a parameter that is not found, the parameter itself (`daily/data/temperature_air_mean_2m`, GH-4466);
    3. the closest name by spelling. A parameter's or a dataset's has to be of the same quantity (see
       `_keeps_the_quantity`) and, for a parameter whose name states a statistic (`_stated_statistic`), the guess is
       held to it (`_closest_name`); where it is not, nothing is guessed. At a resolution with one dataset a parameter's
       hint is written whole (`_written_whole`, `_one_dataset_prefix`, GH-4575), the parameter its code names if it
       is a code; where there is none the list of names says how to write one.

    A dataset that is not found but is one of another resolution (`daily/air_temperature`, a dataset of `hourly` and
    `10_minutes`) is said to be that (`_of_other_resolutions`), after the hint of this resolution (its whole strings or
    the spelling), and with the whole strings of the dataset of that name where it has the `parameter` and the hint
    has room (`_said_of_other_resolutions`, GH-4481). `elsewhere` are the resolutions it was not asked in; the
    metadata is not reached from a resolution, so the caller that has it passes them.

    The names follow closest first: what the hint names, then the datasets that have the parameter, then the names of
    the same quantity (`_keeps_the_quantity`, strict), then the others, each by spelling. `budget` is the characters
    of the names (none for 0) and `hints` how many whole strings are offered at most.
    """
    models = list(models)
    candidates = sorted({name for model in models for name in _names(model)})
    item_search = str(item).strip().lower()
    renamed = (
        _renamed_hint(item_search, {model.name.lower() for model in models}, dataset) if kind == "parameters" else ""
    )
    suggestion = renamed
    prefix = _one_dataset_prefix(kind, dataset)
    if kind == "resolutions" and RENAMED_RESOLUTIONS.get(item_search) in candidates:
        suggestion = f" It was renamed to '{RENAMED_RESOLUTIONS[item_search]}'."
    named_by_rename = re.search(r"'([^']+)'", renamed)
    hinted = {named_by_rename.group(1)} if named_by_rename else set()
    # the rename text is as it was; what to write is said after it, whole where the dataset is no choice
    suggestion += _write_after_rename(named_by_rename, prefix)
    holders: set[str] = set()
    offered_here = 0
    where_it_is, whole_there = (
        _of_other_resolutions(item_search, parameter, elsewhere) if kind == "datasets" else ("", [])
    )
    wanted = parameter.strip().lower() if parameter else item_search if kind != "resolutions" else None
    if not suggestion and wanted:
        # the datasets of the resolution that have the name: the dataset that was not found is not among them
        siblings = (
            [model for model in models if isinstance(model, DatasetModel)]
            if kind == "datasets"
            else list(dataset.resolution.datasets if dataset is not None and dataset.resolution is not None else [])
        )
        whole = _whole_strings(item_search, [other for other in siblings if other is not dataset], wanted)
        holders = {holder.name for holder, _ in whole}
        if whole:
            # the resolution that was asked for first: another resolution reads other values
            suggestion = " Did you mean " + " or ".join(f"'{text}'" for _, text in whole[:hints]) + "?"
            offered_here = min(len(whole), hints)
    if not suggestion:
        if kind != "resolutions":
            # a near spelling of another quantity is no hint, the list of available names is the answer then
            candidates = [candidate for candidate in candidates if _keeps_the_quantity(item_search, candidate)]
        close = _closest_name(kind, item_search, models, candidates)
        suggestion = f" Did you mean '{_written_whole(close[0], models, prefix)}'?" if close else ""
        hinted = set(close)
    suggestion += _said_of_other_resolutions(where_it_is, whole_there, hints - offered_here, has_hint=bool(suggestion))

    def bucket(model: _NamedModel) -> int:
        if hinted & set(_names(model)):
            return 0
        if kind == "resolutions":
            return 1
        if model.name in holders:
            return 1
        return 2 if _keeps_the_quantity(item_search, model.name.lower(), strict=True) else 3

    return suggestion, _ranked(item_search, models, bucket)


def _the_one_dataset(kind: str, models: list[_NamedModel], *, as_request: bool) -> DatasetModel | None:
    """Give the one dataset of a resolution, where a dataset that was not found was asked for in a request and it is."""
    if kind != "datasets" or not as_request or len(models) != 1:
        return None
    only = models[0]
    return only if isinstance(only, DatasetModel) and only.resolution is not None else None


def _no_dataset_here(item: str, parameter: str | None, dataset: DatasetModel) -> tuple[str, list[ParameterModel], str]:
    """Say that a dataset a request names is none of a resolution that has one, and list the parameters of the one.

    Where a resolution has one dataset what a caller gets wrong in the place of the dataset is no choice of dataset
    but a parameter written there (`daily/flow`), another provider's dataset (`daily/climate_summary`) or the network
    for the dataset (`daily/hydrology/flow`, whose last part is the parameter): 10 of the 11 refusals of the
    measurement of GH-4575 that had no whole string. The text says that the dataset of the resolution is the one, and
    the parameters are listed, closest first to the parameter written (the name itself, or the part after the dataset),
    with how to write one. Nothing is guessed: a provider's or a network's name is the usual input in that place, and
    the matcher of a parameter's name would read it as the parameter of a short code. Gives the sentence, the
    parameters ranked and the form to write.
    """
    resolution = dataset.resolution
    wanted = (parameter or item).strip().lower()

    def bucket(model: ParameterModel) -> int:
        return 2 if _keeps_the_quantity(wanted, model.name.lower(), strict=True) else 3

    sentence = f" It is no dataset of '{resolution.name}', whose one dataset is '{dataset.name}'."
    return sentence, _ranked(wanted, list(dataset), bucket), f"{resolution.name}/{dataset.name}/"


#: the datasets a resolution may have for its strings to name each: more are written as `<dataset>`
_DATASETS_NAMED = 3
#: the characters the forms of a refused resolution may take where the network has several: the closest come first
_FORMS_BUDGET = 250
#: the characters of the datasets a resolution written alone is told with
_DATASETS_LISTED_BUDGET = 160


def _forms_of(resolution: ResolutionModel) -> str:
    """Write what to write for a resolution: the strings of its datasets, and the one of a parameter of the first.

    `'subdaily/data' or 'subdaily/data/<name>'` where it has one dataset, `'daily/core', 'daily/others' or
    'daily/core/<name>'` where it has a few; where it has more the dataset is the placeholder, which `coverage` lists
    (GH-4319).
    """
    datasets = [dataset.name for dataset in resolution.datasets]
    if len(datasets) > _DATASETS_NAMED:
        datasets = ["<dataset>"]
    strings = [f"'{resolution.name}/{dataset}'" for dataset in datasets]
    strings.append(f"'{resolution.name}/{datasets[0]}/<name>'")
    return f"{', '.join(strings[:-1])} or {strings[-1]}"


@dataclass
class _FormsPlan:
    """How much of the strings to write the refusals of a request of several unknown resolutions say, GH-4319.

    `level` is `all` (each entry the closest resolutions within `_FORMS_BUDGET`), `first` (the first entry as `all`, the
    others one resolution), `first-only` (the first entry alone) or `none` (no entry: the text is what it was before
    the forms). A resolution is written once in a text: `seen` are those already written, which a later entry leaves
    out. `_fit_problems` takes the levels in that order, so the strings are what gives way first where the text of a
    request does not fit, before another entry's hint, list or the entry itself.
    """

    level: str = "all"
    seen: set[str] = field(default_factory=set)
    entries: int = 0


# set by `parse_parameters` for the request it reads; unset where a metadata is searched directly
_FORMS_PLAN: ContextVar[_FormsPlan | None] = ContextVar("_FORMS_PLAN", default=None)


def _by_nearness_in_time(item: str, resolutions: list[ResolutionModel]) -> list[ResolutionModel]:
    """Order resolutions by how near they are in time to the one asked for, where that is a `Resolution` (stable).

    `hourly` where a network has `daily` and `monthly` is told `daily` first, whatever the spelling says. A word that
    is no resolution keeps the order it came in (its spelling, `_ranked`).
    """
    order = [member.value for member in Resolution]
    asked = str(item).strip().lower()
    if asked not in order:
        return resolutions

    def distance(model: ResolutionModel) -> int:
        return abs(order.index(model.name) - order.index(asked)) if model.name in order else len(order)

    return sorted(resolutions, key=distance)


def _write_resolution_forms(item: str, ranked: list[Any], plan: _FormsPlan | None = None) -> str:
    """Say what to write instead of a resolution the network does not have, for the resolutions it has, closest first.

    The refusal says which resolution is unknown and lists the network's; a caller that asked for `hourly` where the
    network has `subdaily` still did not know it was to write `subdaily/data`, and gave up (GH-4319). `ranked` is
    the order of the names, which puts the resolution the hint names first, and a word that is a resolution is told
    the resolutions nearest in time first (`_by_nearness_in_time`); at most `_FORMS_BUDGET` characters. In a request
    (`plan`) a resolution is written once, and how many are written follows the `_FormsPlan`.
    """
    resolutions = _by_nearness_in_time(
        item, [model for model in ranked if isinstance(model, ResolutionModel) and model.datasets]
    )
    level = plan.level if plan is not None else "all"
    first = plan is None or plan.entries == 0
    plan_seen = plan.seen if plan is not None else set()
    if level == "none" or (level == "first-only" and not first):
        return ""
    sentences: list[str] = []
    for resolution in resolutions:
        if resolution.name in plan_seen:
            continue
        sentence = _forms_of(resolution)
        if sentences and ((level == "first" and not first) or len("; ".join([*sentences, sentence])) > _FORMS_BUDGET):
            break
        sentences.append(sentence)
        if plan is not None:
            plan.seen.add(resolution.name)
    if sentences and plan is not None:
        plan.entries += 1
    return f" Write {'; '.join(sentences)}" if sentences else ""


def _hint_and_names(
    kind: str,
    item: str,
    models: Iterable[_NamedModel],
    *,
    dataset: DatasetModel | None = None,
    parameter: str | None = None,
    budget: int = _NAMES_BUDGET,
    hints: int = _HINTS_SHOWN,
    elsewhere: Iterable[ResolutionModel] = (),
    as_request: bool = False,
) -> tuple[str, str]:
    """Write what follows the name in the message of a name that no model matched: a hint, and the names.

    See `_suggestion_and_ranking`; `budget` is the characters of the names (none for 0). While a request is fitted
    (`_fit_problems`) the hint and the ranking of a name are kept, as only the names that are told change. A dataset
    that was asked for in a request (`as_request`) of a resolution that has one, and that no hint was found for, is
    said to be none (`_no_dataset_here`), and the parameters are the names that follow.
    """
    models = list(models)
    elsewhere = tuple(elsewhere)
    cache = _RANKINGS.get()
    key = (kind, item, parameter, hints, id(dataset), tuple(map(id, models)), tuple(map(id, elsewhere)), as_request)
    if cache is not None and key in cache:
        suggestion, ranked, names_kind, form = cache[key]
    else:
        ranked: list[Any]
        suggestion, ranked = _suggestion_and_ranking(
            kind, item, models, dataset=dataset, parameter=parameter, hints=hints, elsewhere=elsewhere
        )
        names_kind = kind
        # where there is no whole string to give, the list says how to write one
        form = "" if suggestion else _one_dataset_prefix(kind, dataset)
        only = _the_one_dataset(kind, models, as_request=as_request)
        if only is not None and not suggestion:
            suggestion, ranked, form = _no_dataset_here(item, parameter, only)
            names_kind = "parameters"
        if cache is not None:
            cache[key] = (suggestion, ranked, names_kind, form)
    names = _names_text(names_kind, ranked, budget, form)
    if kind == "resolutions" and as_request:
        # the sentence ends where the names begin, or where the next problem of a request does
        renamed_to = RENAMED_RESOLUTIONS.get(str(item).strip().lower())
        # a resolution that was renamed is told as what it is now: no other is a way to write it
        resolutions = cast("list[ResolutionModel]", ranked)  # the models of kind "resolutions"
        only = [model for model in resolutions if renamed_to in _names(model)] if renamed_to else []
        written = _write_resolution_forms(item, only or resolutions, _FORMS_PLAN.get())
        return suggestion + written, f".{names}" if written and names else names
    return suggestion, names


def _not_found(
    kind: str,
    item: str,
    models: Iterable[_NamedModel],
    *,
    dataset: DatasetModel | None = None,
    parameter: str | None = None,
    budget: int = _NAMES_BUDGET,
    hints: int = _HINTS_SHOWN,
    elsewhere: Iterable[ResolutionModel] = (),
    as_request: bool = False,
) -> str:
    """Build the message for a name that no model matched: the name, a hint, and the names closest to it.

    See `_hint_and_names`; `parameter` is the parameter that was asked for with a dataset that is not found, `budget`
    the characters the names may take, `hints` how many whole strings the hint offers and `elsewhere` the resolutions
    a dataset that is not found may be one of. `as_request` says the name was asked for in a request, not looked up.
    """
    suggestion, names = _hint_and_names(
        kind,
        item,
        models,
        dataset=dataset,
        parameter=parameter,
        budget=budget,
        hints=hints,
        elsewhere=elsewhere,
        as_request=as_request,
    )
    return f"'{item}'.{suggestion}{names}"


def unknown_name_message(
    kind: str,
    item: str,
    where: str,
    models: Iterable[_NamedModel],
    *,
    budget: int = _NAMES_BUDGET,
    elsewhere: Iterable[ResolutionModel] = (),
) -> str:
    """Build the message of a resolution or a dataset that a network does not have, as `discover()` raises it.

    `elsewhere` are the resolutions of the network that were left out of the search, one of which may have the dataset.
    """
    suggestion, names = _hint_and_names(kind, item, models, budget=budget, elsewhere=elsewhere)
    noun = "Resolution" if kind == "resolutions" else "Dataset"
    return f"{noun} '{item}' not found in {where}.{suggestion}{names}"


class _CanonicalName(NamedTuple):
    """A canonical parameter's name as the matcher reads a model: a name that no network's metadata qualifies."""

    name: str
    name_original: str


def unknown_parameter_hint(item: str, names: Iterable[str]) -> str:
    """Write what follows the refusal of a parameter's name that none of the canonical `names` has.

    The hint and the closest names, as the message of a parameter a request does not find has them.
    """
    # the matcher reads the two names of a parameter alone, so these stand for parameters of no network
    models = cast("list[ParameterModel]", [_CanonicalName(name, name) for name in names])
    suggestion, listed = _hint_and_names("parameters", item, models)
    # `coverage` lists a network's names, and this refusal is of no network
    return f"{suggestion}{listed}".replace("; `coverage` lists them all", "")


def is_quality_flag(parameter: ParameterModel) -> bool:
    """Say whether a parameter is a quality flag of the source, which the canonical table marks (`quality_flag`)."""
    canonical = PARAMETERS.get(parameter.name)
    return canonical is not None and canonical.quality_flag


def quality_flags_of(dataset: DatasetModel, parameters: Iterable[ParameterModel] | None = None) -> list[ParameterModel]:
    """Give the quality flags of `dataset` that qualify the `parameters` read (all of the dataset's, if none are given).

    A source that writes more than one quality column puts each before the parameters it qualifies (DWD's daily
    `climate_summary`: `QN_3` FX FM, then `QN_4` and the rest), so a parameter belongs to the quality flag before it
    in the dataset's declaration, which mirrors the order of the file. `DwdObservationValues._tidy_up_df` does the
    same at parse time. A parameter that no flag precedes belongs to the first one, so that a dataset with a single
    quality flag has it for every parameter whatever its place. The flags come back in the dataset's order, once each;
    a dataset without a quality flag has none.
    """
    flags = [parameter for parameter in dataset.parameters if is_quality_flag(parameter)]
    if not flags or parameters is None:
        return flags
    wanted = {parameter.name_original for parameter in parameters}
    belonging: list[str] = []
    current = flags[0]
    for parameter in dataset.parameters:
        if is_quality_flag(parameter):
            current = parameter
        elif parameter.name_original in wanted and current.name_original not in belonging:
            belonging.append(current.name_original)
    return [flag for flag in flags if flag.name_original in belonging]


class ParameterModel(BaseModel):  # noqa: PLW1641
    """Parameter model for a provider.

    A provider declares only what it itself knows: the canonical ``name`` as a foreign key into
    ``PARAMETERS``, the source's own ``name_original`` and the source's ``unit``. The ``unit_type``
    is a property of the measured quantity rather than of the provider, so it is read from the
    canonical table instead of being declared -- see ``unit_type`` below.
    """

    model_config = ConfigDict(extra="forbid")

    name: str
    name_original: str
    unit: str
    description: str | None = None
    #: where this parameter's stamp sits in the row's interval, for a dataset whose parameters differ; None
    #: for a parameter that has the position of its dataset (see `effective_timestamp_position`)
    timestamp_position: TimestampPosition | None = None
    #: what this value is relative to its interval, declared only where the canonical name states none (a plain name:
    #: `temperature_air_2m`) and the source says it: `instant` is a single reading, not a statistic over a window (a
    #: mean over at most 5 minutes counts as one, GH-2660). The description of the row says when it was taken, and the
    #: `timestamp_position`, where it is `instant`, that it is at the stamp. None for a name the table decides (a
    #: provider cannot override `_mean`), and for a source that states nothing; read it through `effective_aggregation`.
    #: `tests/metadata/test_aggregation_declared.py` holds both (GH-3134)
    aggregation: Aggregation | None = None
    # the back-reference its dataset sets once it holds this parameter, so it is None until then; typing
    # it optional would put a None check in front of every read of `parameter.dataset`
    dataset: SkipValidation[DatasetModel] = Field(default=None, exclude=True, repr=False)  # ty: ignore[invalid-assignment]

    @property
    def unit_type(self) -> UnitType:
        """The unit type of the measured quantity, from the canonical parameter table.

        Resolved on access rather than at import, so an unknown name is caught by
        ``tests/test_api.py::test_metadata_parameter_table`` rather than by every user paying a
        table lookup per declaration on every interpreter start.

        A plain property rather than a ``computed_field``, so it does not reappear in
        ``model_dump()``. It is derived from ``name``, and re-emitting it per declaration would
        put back at the serialization layer the duplication this model exists to remove. Callers
        that want it from a dump can look the name up in ``PARAMETERS``; ``discover()`` and the
        REST and CLI responses build their own dicts and report it as before.
        """
        try:
            return PARAMETERS[self.name].unit_type
        except KeyError:
            msg = f"'{self.name}' is not a canonical parameter name"
            raise KeyError(msg) from None

    @property
    def effective_timestamp_position(self) -> TimestampPosition | None:
        """Where the stamp of this parameter sits in its interval: its own declaration, else its dataset's.

        A dataset has a position only where its page row states it for every parameter, so a parameter under a dataset
        value always has that position or its own override, and None means not stated. A dataset with a parameter the
        row does not cover is mixed and declares None (`tests/test_docs.py`), so there is no way, and no need, to
        say "not stated" under a value.
        """
        return self.timestamp_position or self.dataset.timestamp_position

    @property
    def effective_aggregation(self) -> Aggregation | None:
        """What the value is relative to its interval: the canonical value of its name, else its own declaration.

        A name the table decides (`_mean`, `_max`, `count_`, ...) always has the canonical value, since a declaration on
        such a name is refused by the tests; a plain name has the provider's declaration where the source states a
        statistic or a reading, and None where it states nothing ("not stated", not "a reading").
        """
        return PARAMETERS[self.name].aggregation or self.aggregation

    def __eq__(self, other: object) -> bool:
        """Compare two parameters."""
        if not isinstance(other, ParameterModel):
            return False
        return (
            self.name == other.name
            and self.name_original == other.name_original
            # unit_type is derived from name, so comparing it would be redundant
            and self.unit == other.unit
            and self.description == other.description
            and self.timestamp_position == other.timestamp_position
            and self.aggregation == other.aggregation
            # don't compare the dataset object itself because it'd be circular
            and self.dataset.name == other.dataset.name
            and self.dataset.resolution.name == other.dataset.resolution.name
        )


_COUNTRY_CODE = re.compile(r"[A-Z]{2}")


# Where the stations of a network are (GH-3456). The `country` of a provider is the country of the agency that runs it
# and says nothing of that: the forecast lists of `dwd/mosmix` have stations on every continent. A network declares
# its extent once, in its metadata, and the tests hold the declaration to its station list where it can be read: the
# box contains every station and is no wider than the stations by more than `EXTENT_SLACK`, a global network has
# stations on five continents. The `continents` are declared by hand, as the areas the network is meant to serve (a
# few outlying territories may be named or left out), and checked in one direction: each has a station within a
# margin of its box. A dataset whose list is narrower than its network's declares an extent of its own, which lies
# within the network's, and a dataset of a national network is national.
class Extent(BaseModel):
    """Where the stations of a network are, which the country of its provider does not say."""

    model_config = ConfigDict(extra="forbid", frozen=True, title="Extent")

    scope: ExtentScope = Field(description=_SCOPE)
    # tuples, so that an extent is hashable as the frozen model it is (and `ProviderTerms` with it); arrays in JSON
    continents: tuple[Continent, ...] = Field(min_length=1, description=_CONTINENTS)
    country_codes: tuple[str, ...] = Field(default=(), description=_COUNTRIES)
    bbox: tuple[float, ...] = Field(min_length=4, max_length=4, description=_BBOX)

    @field_validator("continents")
    @classmethod
    def _validate_continents(cls, value: tuple[Continent, ...]) -> tuple[Continent, ...]:
        """Refuse a continent named twice."""
        if len(set(value)) != len(value):
            msg = f"continents names a continent twice: {list(value)}"
            raise ValueError(msg)
        return value

    @field_validator("country_codes")
    @classmethod
    def _validate_country_codes(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        """Refuse a code that is no two capital letters, and a country named twice."""
        for code in value:
            if not _COUNTRY_CODE.fullmatch(code):
                msg = f"{code!r} is no ISO 3166-1 alpha-2 code: two capital letters"
                raise ValueError(msg)
        if len(set(value)) != len(value):
            msg = f"country_codes names a country twice: {list(value)}"
            raise ValueError(msg)
        return value

    @field_validator("bbox")
    @classmethod
    def _validate_bbox(cls, value: tuple[float, ...]) -> tuple[float, ...]:
        """Refuse a box that is not `[west, south, east, north]` on Earth, with the west not east of the east."""
        west, south, east, north = value
        if not (-180 <= west <= east <= 180 and -90 <= south <= north <= 90):
            msg = f"bbox {list(value)} is no [west, south, east, north] on Earth, with west <= east and south <= north"
            raise ValueError(msg)
        return value

    @model_validator(mode="after")
    def _validate_scope(self) -> Extent:
        """Hold the scope to what it says of the countries, continents and box."""
        problems = []
        if self.scope == "national" and len(self.country_codes) > 1:
            problems.append("a national network is one country's")
        if self.scope == "global":
            if self.country_codes:
                problems.append("a global network is bound to no country")
            if tuple(self.bbox) != WORLD_BBOX:
                problems.append(f"a global network has the box of the Earth {list(WORLD_BBOX)}")
            if len(self.continents) < 5:
                problems.append("a global network has stations on at least five continents")
        if self.scope == "regional":
            if len(self.country_codes) == 1:
                problems.append("a regional network is bound to no single country, which is a national one")
            if not self.country_codes and tuple(self.bbox) == WORLD_BBOX and len(self.continents) >= 5:
                problems.append("a network of the box of the Earth and five continents is a global one")
        if problems:
            msg = f"extent {self.scope!r}: {'; '.join(problems)}"
            raise ValueError(msg)
        return self

    # No return annotation, on purpose: pydantic makes the schema of an answer from it, and any type but the model's
    # own would take the members out of the OpenAPI document. In an answer the extent is kept short (GH-3456): no
    # `country_codes` where there are none or for a national network (the country is the provider's `country_code`), and
    # a whole degree without its `.0`.
    @model_serializer(mode="wrap", when_used="json")
    def _report(self, handler: SerializerFunctionWrapHandler):  # noqa: ANN202
        """Leave out of an answer what the rules above say already."""
        serialized = handler(self)
        if self.scope == "national" or not self.country_codes:
            serialized.pop("country_codes", None)
        serialized["bbox"] = [int(value) if float(value).is_integer() else value for value in serialized["bbox"]]
        return serialized

    def same_as(self, other: Extent) -> bool:
        """Tell whether two extents say the same, whatever the order they name the continents and countries in."""
        return (
            self.scope == other.scope
            and set(self.continents) == set(other.continents)
            and set(self.country_codes) == set(other.country_codes)
            and self.bbox == other.bbox
        )


class DatasetModel(BaseModel):  # noqa: PLW1641
    """Dataset model for a provider."""

    model_config = ConfigDict(extra="forbid")

    name: str
    name_original: str
    grouped: bool  # if parameters are grouped together e.g. in one file
    periods: list[Period]
    description: str | None = None
    date_required: bool
    parameters: list[ParameterModel]
    #: where the stamp of every parameter sits in the row's interval, null where that is not stated or the
    #: parameters differ (they then declare it themselves); declared here once, held to `docs/data/time_reference/`
    timestamp_position: TimestampPosition | None = None
    #: where the stations of the dataset are where that is less than the network's (`dwd/dmo` is global, its `icon_eu`
    #: dataset is Europe): null for a dataset that has the extent of its network (GH-3456)
    extent: Extent | SkipJsonSchema[None] = None
    #: the DOI the provider states for citing this dataset, without a resolver in front; null where it states none
    doi: str | None = Field(default=None, pattern=r"^10\.\d{4,9}/\S+$")
    # the back-reference its resolution sets once it holds this dataset (see `ParameterModel.dataset`)
    resolution: SkipValidation[ResolutionModel] = Field(default=None, exclude=True, repr=False)  # ty: ignore[invalid-assignment]

    def __init__(self, **data: Any) -> None:  # noqa: ANN401
        """Initialize the dataset model."""
        super().__init__(**data)
        for parameter in self.parameters:
            parameter.dataset = self

    def __eq__(self, other: object) -> bool:
        """Compare two datasets."""
        if not isinstance(other, DatasetModel):
            return False
        return (
            self.name == other.name
            and self.name_original == other.name_original
            and self.grouped == other.grouped
            and self.periods == other.periods
            and self.description == other.description
            and self.timestamp_position == other.timestamp_position
            and self.doi == other.doi
            and self.parameters == other.parameters
            # don't compare the resolution object itself because it'd be circular
            and self.resolution.name == other.resolution.name
        )

    def __getitem__(self, item: str | int) -> ParameterModel:
        """Get a parameter by name."""
        if isinstance(item, int):
            return self.parameters[item]
        parameter = _find(self.parameters, item)
        if parameter is None:
            parameter = self._aliased(item)
        if parameter is None:
            # the parameters of the dataset are those it iterates over, which the message lists (GH-2641)
            raise KeyError(_not_found("parameters", item, self, dataset=self))
        return parameter

    def __getattr__(self, item: str) -> ParameterModel:
        """Get a parameter by name."""
        parameter = _find(self.parameters, item)
        if parameter is None:
            parameter = self._aliased(item)
        if parameter is None:
            raise AttributeError(_not_found("parameters", item, self, dataset=self))
        return parameter

    def _aliased(self, item: str) -> ParameterModel | None:
        """Find the parameter that `item` is an alias of (`wetterdienst.metadata.aliases`), and tell the caller it is.

        None for a name that is no alias, or whose alias leads to a name this dataset does not have.
        """
        # the back-reference is None while the dataset is built, and an attribute looked up then is no alias
        resolution = self.__dict__.get("resolution")
        if resolution is None:
            return None
        alias = find_alias(resolution.metadata_name, resolution.name, self.name, item.strip().lower())
        parameter = _find(self.parameters, alias.new) if alias else None
        if alias is not None and parameter is not None:
            use_alias(item, alias)
        return parameter

    # on purpose, not pydantic's iteration over (name, value) pairs of the fields: a model here is iterated
    # as the collection of its parameters. The quality flags are not among them (`is_quality_flag`): they come back
    # in the `quality_flags` column of the parameter they belong to and cannot be requested, so everything that lists
    # what a dataset offers (this iterator, `discover()`, the list in a not-found message) leaves them out, while a
    # name that is looked up is found whatever it is, and answered with the explanation of `search_parameter`
    def __iter__(self) -> Iterator[ParameterModel]:  # ty: ignore[incompatible-method-override]
        """Iterate over all parameters but the quality flags."""
        return iter(parameter for parameter in self.parameters if not is_quality_flag(parameter))


class ResolutionModel(BaseModel):
    """Resolution model for a provider."""

    model_config = ConfigDict(extra="forbid")

    name: str
    name_original: str
    value: Resolution = Field(alias="name", exclude=True, repr=False)  # this is just to make the code more readable
    periods: list[Period] | None = None
    description: str | None = None
    date_required: bool | None = None
    datasets: list[DatasetModel]
    # the name of the provider's metadata declaration, which `MetadataModel` sets once it holds this
    # resolution, so that a dataset can tell which provider it belongs to (see `RENAMED_PARAMETERS_IN_DATASET`)
    metadata_name: str = Field(default="", exclude=True, repr=False)

    @field_validator("datasets", mode="before")
    @classmethod
    def validate_datasets(cls, v: list[dict], validation_info: ValidationInfo) -> list[dict]:
        """Validate datasets and set resolution for each dataset.

        Reads the two cascading fields with ``get``: a field that failed its own validation is not
        in ``validation_info.data`` at all, and indexing it would replace pydantic's report of what
        was actually wrong -- an unknown period, say -- with a bare ``KeyError('periods')``.

        A dataset that would have inherited such a field is then left out rather than validated:
        it would otherwise be reported as missing a field it deliberately omits, once per dataset
        -- 110 times over for one mistyped period in a `DwdPhenologyMetadata` resolution -- burying
        the one error that is real. A dataset declaring the field itself is validated as usual, so
        anything else wrong with it is still reported.
        """
        if "periods" not in validation_info.data:
            v = [dataset for dataset in v if dataset.get("periods")]
        if "date_required" not in validation_info.data:
            v = [dataset for dataset in v if dataset.get("date_required") is not None]
        periods = validation_info.data.get("periods")
        date_required = validation_info.data.get("date_required")
        if periods:
            for dataset in v:
                if not dataset.get("periods"):
                    dataset["periods"] = periods
        if date_required is not None:
            for dataset in v:
                if dataset.get("date_required") is None:
                    dataset["date_required"] = date_required
        return v

    def __init__(self, **data: Any) -> None:  # noqa: ANN401
        """Initialize the resolution model."""
        super().__init__(**data)
        for dataset in self.datasets:
            dataset.resolution = self

    def __getitem__(self, item: str | int) -> DatasetModel:
        """Get a dataset by name."""
        if isinstance(item, int):
            return self.datasets[item]
        dataset = _find(self.datasets, item)
        if dataset is None:
            raise KeyError(_not_found("datasets", item, self.datasets))
        return dataset

    def __getattr__(self, item: str) -> DatasetModel:
        """Get a dataset by name."""
        dataset = _find(self.datasets, item)
        if dataset is None:
            raise AttributeError(_not_found("datasets", item, self.datasets))
        return dataset

    # on purpose, not pydantic's iteration over (name, value) pairs of the fields: a model here is iterated
    # as the collection of its datasets
    def __iter__(self) -> Iterator[DatasetModel]:  # ty: ignore[incompatible-method-override]
        """Iterate over all datasets."""
        return iter(self.datasets)


class LicenseModel(BaseModel):
    """The terms a provider publishes its data under, as the provider states them (GH-2561).

    `spdx_id` is the identifier of the licence in the SPDX list, or an SPDX expression where the
    provider names two that both apply (`CC-BY-4.0 AND NLOD-2.0`, MET Norway's); null where the terms
    have no SPDX identifier, which is then told by `name` and `url` alone. `url` is a page of the
    licence or of the provider's own terms, whichever states them.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    spdx_id: str | None
    name: str
    url: str


def _extent_problems(extent: Extent, country_code: str | None) -> list[str]:
    """Say where the extent of a network is not the one of its provider: a national one names the provider's country."""
    if extent.scope == "national" and extent.country_codes != (country_code,):
        return [f"a national extent names {list(extent.country_codes)}, the country of the provider is {country_code}"]
    return []


@dataclass(frozen=True)
class ProviderTerms:
    """What a network without a metadata model says of its provider: the same fields a `MetadataModel` has for it.

    The radar products and the warnings of `dwd` are standalone networks (`NetworkKind`), have no resolutions or
    parameters to declare and so no `MetadataModel`, but an answer about them names who published the data and
    under which terms all the same (GH-3059).
    """

    name_local: str
    name_english: str
    country: str
    country_code: str | None
    copyright: str
    license: LicenseModel | None
    attribution: str | None
    url: str
    extent: Extent

    def __post_init__(self) -> None:
        """Hold a national network to the country of its provider, as `MetadataModel` does."""
        problems = _extent_problems(self.extent, self.country_code)
        if problems:
            msg = f"the extent of the network: {'; '.join(problems)}"
            raise ValueError(msg)


#: the columns of a stations frame that carry a station's WMO number, WIGOS identifier and ICAO code
StationIdColumn = Literal["wmo_id", "wigos_id", "icao_id"]


class StationIdList(BaseModel):
    """The one station list of a network that the search for a WMO, WIGOS or ICAO id reads (GH-4075).

    A network that publishes some of the three ids with its stations declares the list to look them up in: the
    resolution and the dataset (every dataset of a network may list other stations, which the answer says by naming the
    list it read) and the id columns that list fills. A network that declares none is not asked. The tests hold the
    declaration to the list: the columns it names are the ones the station list of the network fills, so a network that
    starts to publish an id, or stops, is told here and not found out by a search that misses it.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    resolution: str
    dataset: str
    ids: tuple[StationIdColumn, ...] = Field(
        min_length=1,
        description="The id columns the station list of this resolution and dataset fills.",
    )

    @field_validator("ids")
    @classmethod
    def _validate_ids(cls, value: tuple[StationIdColumn, ...]) -> tuple[StationIdColumn, ...]:
        """Refuse an id named twice."""
        if len(set(value)) != len(value):
            msg = f"the id columns {list(value)} name one more than once"
            raise ValueError(msg)
        return value


CC_BY_4_0 = LicenseModel(
    spdx_id="CC-BY-4.0",
    name="Creative Commons Attribution 4.0 International",
    url="https://creativecommons.org/licenses/by/4.0/",
)
CC0_1_0 = LicenseModel(
    spdx_id="CC0-1.0",
    name="Creative Commons Zero v1.0 Universal",
    url="https://creativecommons.org/publicdomain/zero/1.0/",
)
OGL_UK_3_0 = LicenseModel(
    spdx_id="OGL-UK-3.0",
    name="UK Open Government Licence v3.0",
    url="https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/",
)
ETALAB_2_0 = LicenseModel(
    spdx_id="etalab-2.0",
    name="Etalab Open License 2.0",
    url="https://www.data.gouv.fr/pages/legal/licences/etalab-2-0",
)


class MetadataModel(BaseModel):
    """Metadata model for a provider."""

    model_config = ConfigDict(extra="forbid")

    # the name the declaration is bound to, e.g. "DwdObservationMetadata", set by
    # `build_metadata_model`. Unlike the three provider names below it is a name of ours, so it
    # identifies the provider in messages about a request that could not be resolved against it
    # but stays out of the serialized metadata.
    name: str = Field(default="", exclude=True, repr=False)
    name_short: str
    name_english: str
    name_local: str
    country: str
    #: the ISO 3166-1 alpha-2 code of `country` (`DE`); null for a provider of several countries (the declaration
    #: says so by writing `"country_code": None`, so that a new provider cannot leave the question out)
    country_code: str | None
    copyright: str
    #: the terms the provider publishes its data under; null where it states none (the declaration says so
    #: by writing `"license": None`, so that a new provider cannot leave the question out)
    license: LicenseModel | None
    #: the credit line a user of the data has to give: the provider's own wording where it states one, else
    #: its name as the rights holder; null where the provider states none or asks for none
    attribution: str | None
    url: str
    kind: TimeseriesKind
    #: where the stations of the network are, which is no statement about the provider's `country` (a declaration
    #: has to give it, so that a new network cannot leave the question out)
    extent: Extent
    timezone: TimeZoneName
    auth: bool = False
    #: the station list a search for a WMO, WIGOS or ICAO id reads and the id columns it fills (GH-4075); null for a
    #: network whose stations carry none of them, which that search leaves out
    station_id_list: StationIdList | None = None
    resolutions: list[ResolutionModel]

    @field_validator("country_code")
    @classmethod
    def _validate_country_code(cls, value: str | None) -> str | None:
        """Refuse a country code that is no two capital letters, which is how an alpha-2 code is written."""
        if value is not None and not _COUNTRY_CODE.fullmatch(value):
            msg = f"{value!r} is no ISO 3166-1 alpha-2 code: two capital letters, or null for several countries"
            raise ValueError(msg)
        return value

    @model_validator(mode="after")
    def _validate_extent_country(self) -> MetadataModel:
        """Hold a national network to the country of its provider, which is the one the extent names."""
        problems = _extent_problems(self.extent, self.country_code)
        if problems:
            raise ValueError(problems[0])
        return self

    @model_validator(mode="after")
    def _validate_station_id_list(self) -> MetadataModel:
        """Hold the declared list of the station ids to a resolution and a dataset the network has."""
        declared = self.station_id_list
        if declared is None:
            return self
        resolution = _find(self.resolutions, declared.resolution)
        if resolution is None:
            msg = f"station_id_list: {_not_found('resolutions', declared.resolution, self.resolutions)}"
            raise ValueError(msg)
        if _find(resolution.datasets, declared.dataset) is None:
            msg = f"station_id_list: {_not_found('datasets', declared.dataset, resolution.datasets)}"
            raise ValueError(msg)
        return self

    @model_validator(mode="after")
    def _validate_dataset_extents(self) -> MetadataModel:
        """Hold the extent of a dataset to lie within its network's, to differ from it, and to be national in one."""
        network = self.extent
        west, south, east, north = network.bbox
        problems = []
        for resolution in self.resolutions:
            for dataset in resolution.datasets:
                own = dataset.extent
                if own is None:
                    continue
                label = f"{resolution.name}/{dataset.name}"
                inside = own.bbox[0] >= west and own.bbox[1] >= south and own.bbox[2] <= east and own.bbox[3] <= north
                if not inside:
                    problems.append(
                        f"{label}: its bbox {list(own.bbox)} is not within the network's {list(network.bbox)}"
                    )
                if not set(own.continents) <= set(network.continents):
                    ours, theirs = list(own.continents), list(network.continents)
                    problems.append(f"{label}: its continents {ours} are not the network's {theirs}")
                if network.country_codes and not set(own.country_codes) <= set(network.country_codes):
                    ours, theirs = list(own.country_codes), list(network.country_codes)
                    problems.append(f"{label}: its country_codes {ours} are not the network's {theirs}")
                problems += [f"{label}: {problem}" for problem in _extent_problems(own, self.country_code)]
                if network.scope == "national" and own.scope != "national":
                    problems.append(f"{label}: a dataset of a national network is national, not {own.scope}")
                if own.same_as(network):
                    problems.append(f"{label}: its extent is the network's, which a dataset leaves out")
        if problems:
            msg = "the extent of a dataset lies within the extent of its network: " + "; ".join(problems)
            raise ValueError(msg)
        return self

    def model_post_init(self, _context: object, /) -> None:
        """Tell each resolution which declaration it belongs to."""
        super().model_post_init(_context)
        for resolution in self.resolutions:
            resolution.metadata_name = self.name

    def __getitem__(self, item: str | int) -> ResolutionModel:
        """Get a resolution by name."""
        if isinstance(item, int):
            return self.resolutions[item]
        resolution = _find(self.resolutions, item)
        if resolution is None:
            raise KeyError(_not_found("resolutions", item, self.resolutions))
        return resolution

    def __getattr__(self, item: str) -> ResolutionModel:
        """Get a resolution by name.

        Alternatively, this still finds any other attribute that is not a resolution.
        """
        resolution = _find(self.resolutions, item)
        if resolution is None:
            # pydantic defines `__getattr__` only outside `TYPE_CHECKING`, so a checker does not see it
            return super().__getattr__(item)  # ty: ignore[missing-attribute]
        return resolution

    # on purpose, not pydantic's iteration over (name, value) pairs of the fields: a model here is iterated
    # as the collection of its resolutions
    def __iter__(self) -> Iterator[ResolutionModel]:  # ty: ignore[incompatible-method-override]
        """Iterate over all resolutions."""
        return iter(self.resolutions)

    def search_parameter(
        self, parameter_search: ParameterSearch, budget: int = _NAMES_BUDGET, hints: int = _HINTS_SHOWN
    ) -> list[ParameterModel]:
        """Search for a parameter in the metadata.

        Raises a ``KeyError`` naming the part that did not match -- resolution, dataset or
        parameter -- with the names closest to it, so a caller that drops the request
        can say why it dropped it. `budget` is the number of characters the names may take (none for 0) and `hints` how
        many whole strings the hint offers at most.
        """
        resolution = _find(self.resolutions, parameter_search.resolution)
        if resolution is None:
            raise KeyError(
                _not_found(
                    "resolutions",
                    parameter_search.resolution,
                    self.resolutions,
                    budget=budget,
                    hints=hints,
                    as_request=True,
                )
            )
        dataset = _find(resolution.datasets, parameter_search.dataset)
        if dataset is None:
            raise KeyError(
                _not_found(
                    "datasets",
                    parameter_search.dataset,
                    resolution.datasets,
                    parameter=parameter_search.parameter,
                    budget=budget,
                    hints=hints,
                    elsewhere=[other for other in self.resolutions if other is not resolution],
                    as_request=True,
                )
            )
        if not parameter_search.parameter:
            # iterating the dataset leaves out its quality flags, see DatasetModel.__iter__
            return [*dataset]
        # searched over all parameters rather than over the dataset's iterator, so that a quality
        # flag is answered with the explanation below instead of with "no such parameter"
        parameter = _find(dataset.parameters, parameter_search.parameter)
        if parameter is None:
            parameter = dataset._aliased(parameter_search.parameter)  # noqa: SLF001
        if parameter is None:
            raise KeyError(
                _not_found(
                    "parameters", parameter_search.parameter, dataset, dataset=dataset, budget=budget, hints=hints
                )
            )
        if is_quality_flag(parameter):
            msg = (
                f"'{parameter_search.parameter}' is a quality flag. Quality flags are returned in the "
                f"'quality_flags' column next to the parameter they belong to and cannot be requested on their own."
            )
            raise KeyError(msg)
        return [parameter]


def _canonical_description(name: str) -> str | None:
    """Return the canonical sentence of a quantity, or None for a name the table does not know.

    An unknown name is left for ``tests/test_api.py::test_metadata_parameter_table`` to report, as
    it is for ``ParameterModel.unit_type``, rather than failing the import of the provider.
    """
    canonical = PARAMETERS.get(name)
    return canonical.description if canonical else None


def build_metadata_model(metadata: dict, name: str) -> MetadataModel:
    """Build a MetadataModel from a dictionary.

    Attaches the descriptions kept in ``metadata.source_descriptions``, for parameters, datasets and
    resolutions alike. Those are the curated descriptions the provider docs tables have always
    carried. A description a provider module already declares wins, since that is a transcription of
    the source's own wording and is only kept where it says at least as much as the curated text.
    ``DERIVED_DESCRIPTIONS`` fills only what no source supplies at all. A parameter none of these
    describes reads the canonical sentence of its quantity from ``PARAMETERS``, so a provider whose
    field means exactly what the quantity means keeps no copy of the sentence to drift from it.

    ``name`` becomes ``MetadataModel.name``. A declaration cannot set it itself: it is the one
    top-level key ``extra="forbid"`` does not reject, and it is a plausible one to write next to
    ``name_short``, ``name_english`` and ``name_local``, where it would be silently overwritten.
    """
    if "name" in metadata:
        msg = f"{name}: 'name' is the name the model is built with and cannot be declared"
        raise ValueError(msg)
    from wetterdienst.metadata.source_descriptions import (  # noqa: PLC0415
        DATASET_DESCRIPTIONS,
        DERIVED_DESCRIPTIONS,
        RESOLUTION_DESCRIPTIONS,
        SOURCE_DESCRIPTIONS,
    )

    # a derived description only fills a gap, never displaces one the source wrote
    parameters = {
        **DERIVED_DESCRIPTIONS.get(name, {}),
        **SOURCE_DESCRIPTIONS.get(name, {}),
    }
    datasets = DATASET_DESCRIPTIONS.get(name, {})
    resolutions = RESOLUTION_DESCRIPTIONS.get(name, {})
    # copied rather than written into: providers commonly build one resolution's parameter list
    # from another's by comprehension, which reuses the very same dicts. Writing a description
    # into those would attach it to every resolution sharing them -- AEMET's annual parameters are
    # its monthly ones minus humidity, so annual read "Monthly mean temperature".
    metadata = {
        **metadata,
        "name": name,
        "resolutions": [
            {
                **resolution,
                "description": resolution.get("description") or resolutions.get(resolution["name"]),
                "datasets": [
                    {
                        **dataset,
                        "description": dataset.get("description")
                        or datasets.get((resolution["name"], dataset["name"])),
                        "parameters": [
                            {
                                **parameter,
                                "description": parameter.get("description")
                                or parameters.get(
                                    (resolution["name"], dataset["name"], parameter["name_original"]),
                                )
                                or _canonical_description(parameter["name"]),
                            }
                            for parameter in dataset["parameters"]
                        ],
                    }
                    for dataset in resolution["datasets"]
                ],
            }
            for resolution in metadata["resolutions"]
        ],
    }
    return MetadataModel.model_validate(metadata)


def _string_to_write(parts: Iterable[object]) -> str:
    """Say which string to write for parts that start with a ``Resolution`` member, else nothing.

    A member is not taken for its name (GH-5139): the refusal gives the string to write, ``'daily/kl'`` for
    ``(Resolution.DAILY, "kl")``. A member on its own names no dataset, so the form is shown.
    """
    first, *rest = list(parts) or [None]
    if not isinstance(first, Resolution) or len(rest) > 2 or not all(isinstance(part, str) and part for part in rest):
        return ""
    names = [first.value, *cast("list[str]", rest or ["<dataset>"])]
    if any(sep in name for name in names for sep in POSSIBLE_SEPARATORS):
        # a source name such as "climate_indices/kl" holds a separator itself, which a joined string would split at
        written = "[(" + ", ".join(f'"{name}"' for name in names) + ")]"
        return f". Write {written} instead."
    return f". Write '{'/'.join(names)}' instead."


ON_UNKNOWN = ("raise", "warn")


def check_on_unknown(on_unknown: str) -> None:
    """Refuse an ``on_unknown`` that is neither ``"raise"`` nor ``"warn"``, listing the two."""
    if on_unknown not in ON_UNKNOWN:
        msg = f"{on_unknown!r} is not a valid on_unknown. Valid values: {', '.join(ON_UNKNOWN)}"
        raise InvalidEnumerationError(msg)


@dataclass
class ParameterSearch:
    """Dataclass to hold a search for a parameter."""

    resolution: str
    dataset: str
    parameter: str | None = None

    @classmethod
    def parse(cls, value: str | Iterable[str] | DatasetModel | ParameterModel) -> ParameterSearch:
        """Parse a string or tuple or DatasetModel or ParameterModel into a ParameterSearch object."""
        if isinstance(value, DatasetModel):
            return ParameterSearch(value.resolution.name, value.name)
        if isinstance(value, ParameterModel):
            return ParameterSearch(value.dataset.resolution.name, value.dataset.name, value.name)
        if isinstance(value, str):
            normalized = value
            for sep in POSSIBLE_SEPARATORS:
                normalized = normalized.replace(sep, "/")
            parts = normalized.split("/")
        elif isinstance(value, Iterable):
            parts = list(value)
        else:
            msg = f"expected {_EXPECTED_PARAMETER}, got {type(value).__name__}{_string_to_write([value])}"
            raise TypeError(msg)
        for part in parts:
            if not isinstance(part, str):
                msg = f"{value!r}: expected the parts as strings, got {type(part).__name__} '{part}'"
                raise TypeError(msg + _string_to_write(parts))
        parts = [part.strip().lower() for part in parts]
        if len(parts) not in (2, 3) or not all(parts):
            msg = (
                f"{value!r}: expected 'resolution/dataset' or 'resolution/dataset/parameter' "
                f"(separator any of {POSSIBLE_SEPARATORS}), or the same as a tuple of its parts"
            )
            raise ValueError(msg)
        parameter = parts[2] if len(parts) == 3 else None
        return ParameterSearch(parts[0], parts[1], parameter)

    def matches(self, parameter: ParameterModel) -> bool:
        """Tell whether a parameter is the one this search names, by any of the names each part is addressed by.

        The same names a request finds a parameter by (`search_parameter`): the canonical and the source's own, in any
        casing, and the name of the `Resolution` member for a resolution. A search that names no parameter (a whole
        dataset) matches none.
        """
        dataset = parameter.dataset
        return (
            self.parameter is not None
            and self.resolution in _names(dataset.resolution)
            and self.dataset in _names(dataset)
            and self.parameter in _names(parameter)
        )

    def concat(self) -> str:
        """Concatenate resolution, dataset and parameter with '/'."""
        return "/".join(filter(None, [self.resolution, self.dataset, self.parameter]))


def _entries(parameters: _PARAMETER_TYPE) -> list[str | Iterable[str] | DatasetModel | ParameterModel]:
    """Split what was asked for into the entries that are each one search."""
    if isinstance(parameters, str | DatasetModel | ParameterModel):
        # "daily/climate_summary" -> ["daily/climate_summary"]
        return [parameters]
    if not isinstance(parameters, Iterable):
        msg = f"expected {_EXPECTED_PARAMETER}, or a sequence of those, got {type(parameters).__name__}"
        raise TypeError(msg + _string_to_write([parameters]))
    # materialized first: the check below would otherwise exhaust an iterator
    entries = cast("list[str | Iterable[str] | DatasetModel | ParameterModel]", list(parameters))
    names = [p for p in entries if isinstance(p, str)]
    # a `Resolution` member is no name (GH-5139), but it stays with the strings of its tuple, so that the refusal
    # can give the whole string to write
    parts = [p for p in entries if isinstance(p, str | Resolution)]
    if entries and len(parts) == len(entries) and all(sep not in p for p in names for sep in POSSIBLE_SEPARATORS):
        # ("daily", "climate_summary") -> [("daily", "climate_summary")]
        return [cast("list[str]", entries)]
    return entries


def _problem_of(parameter_search: ParameterSearch, metadata: MetadataModel, budget: int, hints: int) -> str | None:
    """Say a search that finds nothing as one problem of `parse_parameters`, with the names and hints given, or None."""
    try:
        metadata.search_parameter(parameter_search, budget=budget, hints=hints)
    except KeyError as e:
        return f"{parameter_search.concat()} not found in {metadata.name}: {e.args[0]}"
    return None


def _size(texts: list[str]) -> int:
    """Count the characters of problems as they are told: one text."""
    return len("; ".join(texts))


def _say_brackets_once(texts: list[str]) -> list[str]:
    """Say what the brackets are in the first list that has them and not again: the problems are read as one text."""
    seen = False
    said = []
    for text in texts:
        said_text = text
        if _CODE_HEADER in text:
            said_text = text.replace(f" {_CODE_HEADER}:", ":") if seen else text
            seen = True
        said.append(said_text)
    return said


def _with_names(
    problems: list[str], unknown: dict[int, ParameterSearch], metadata: MetadataModel, budget: int, hints: int
) -> list[str]:
    """Say each unknown name again with `budget` characters for its names and `hints` whole strings at most."""
    again = list(problems)
    for place, parameter_search in unknown.items():
        again[place] = _problem_of(parameter_search, metadata, budget, hints) or problems[place]
    return again


def _fit_by_the_strings(
    problems: list[str], unknown: dict[int, ParameterSearch], metadata: MetadataModel, room: int
) -> list[str] | None:
    """Fit the problems by giving up the strings to write alone, before any hint or list is cut: the problems, or None.

    The strings of the refused resolutions are what gives way first (GH-4319): fewer of them, then the first entry's
    alone; with none the texts are what they were without them.
    """
    for level in ("first", "first-only", "none"):
        plan = _FORMS_PLAN.set(_FormsPlan(level))
        try:
            again = _say_brackets_once(_with_names(problems, unknown, metadata, _NAMES_BUDGET, _HINTS_SHOWN))
        finally:
            _FORMS_PLAN.reset(plan)
        if _size(again) <= room:
            return again
    return None


def _fit_problems(problems: list[str], unknown: dict[int, ParameterSearch], metadata: MetadataModel) -> list[str]:
    """Bring the problems of a request under the limit of an error text, as they are where they are (GH-4466).

    The text of a request with one unknown name is short, but each of several brings its prefix, its hint and its
    names, and fastmcp cuts what passes 1,000 characters. What the brackets of the lists are is said once, in the first
    list that has them. Where the problems do not fit with the hint a request adds (`_ON_UNKNOWN_HINT_LENGTH`), each
    step is measured again, with two whole strings of a hint and then one: the lists are cut to the closest names
    (`_FIT_BUDGETS`, longest first), then only the first problems keep a list (with one `coverage` at the end, which
    says where the others are), then none does. Last only the first problems stay, with how many more there were.
    """
    room = UNKNOWN_NAME_LIMIT - _ON_UNKNOWN_HINT_LENGTH - 1
    said = _say_brackets_once(problems)
    if _size(said) <= room:
        return said
    token = _RANKINGS.set({})
    none_plan = None
    try:
        fitted_whole = _fit_by_the_strings(problems, unknown, metadata, room)
        if fitted_whole is not None:
            return fitted_whole
        none_plan = _FORMS_PLAN.set(_FormsPlan("none"))
        problems = _with_names(problems, unknown, metadata, _NAMES_BUDGET, _HINTS_SHOWN)
        shortened = problems
        for hints in (_HINTS_SHOWN, 1):
            shortened = _with_names(problems, unknown, metadata, 0, hints)
            # a list takes room, so no step with lists fits where the text with none does not
            if _size(shortened) > room:
                continue
            fitted = _fit_with_lists(problems, unknown, metadata, hints, room)
            if fitted is not None:
                return fitted
            if _size([*shortened, _COVERAGE_TAIL]) <= room:
                return [*shortened, _COVERAGE_TAIL]
    finally:
        _RANKINGS.reset(token)
        if none_plan is not None:
            _FORMS_PLAN.reset(none_plan)
    kept = shortened
    for count in range(len(shortened), 0, -1):
        left = len(shortened) - count
        kept = [*shortened[:count], *([f"and {left} more unknown names"] if left else []), _COVERAGE_TAIL]
        if _size(kept) <= room:
            break
    return kept


def _fit_with_lists(
    problems: list[str], unknown: dict[int, ParameterSearch], metadata: MetadataModel, hints: int, room: int
) -> list[str] | None:
    """Fit the problems with names that are told for each unknown name or for the first ones: the problems, or None."""
    for budget in _FIT_BUDGETS:
        shortened = _say_brackets_once(_with_names(problems, unknown, metadata, budget, hints))
        if _size(shortened) <= room:
            return shortened
    longest = _with_names(problems, unknown, metadata, _FIT_BUDGETS[0], hints)
    bare = _with_names(problems, unknown, metadata, 0, hints)
    places = list(unknown)
    for keep in range(len(places) - 1, 0, -1):
        first = {place: longest[place] for place in places[:keep]}
        shortened = _say_brackets_once([first.get(place, text) for place, text in enumerate(bare)])
        if _size([*shortened, _COVERAGE_TAIL]) <= room:
            return [*shortened, _COVERAGE_TAIL]
    return None


def _form_of_bare_resolution_of_datasets(written: str, resolution: ResolutionModel, *, listed: bool) -> str:
    """Say how to write a parameter where only a resolution of several datasets was written (`daily`), GH-4319.

    The dataset is a choice, so the datasets are listed (the first ones, with how many more there are, for the first
    resolution written alone of a request) with the form of the first and the one of a parameter of it:
    `'daily' is a resolution of this network; write 'daily/core' (datasets: core, others) or 'daily/core/<name>'.`
    """
    first = resolution.datasets[0].name
    names = [dataset.name for dataset in resolution.datasets]
    shown: list[str] = []
    for name in names:
        if shown and sum(len(each) + 2 for each in [*shown, name]) > _DATASETS_LISTED_BUDGET:
            break
        shown.append(name)
    more = f", and {len(names) - len(shown)} more; `coverage` lists them all" if len(shown) < len(names) else ""
    datasets = f" (datasets: {', '.join(shown)}{more})" if listed else ""
    return (
        f". '{written}' is a resolution of this network; "
        f"write '{resolution.name}/{first}'{datasets} or '{resolution.name}/{first}/<name>'."
    )


def _form_of_bare_resolution(parameter: object, metadata: MetadataModel, *, listed: bool) -> str:
    """Say how to write a parameter where only a resolution of one dataset was written (`daily`), else nothing.

    The refusal of a name that is no `resolution/dataset` keeps its text; where the one part is a resolution that has
    one dataset, the whole form is known and is told after it, with the parameters of the dataset (the shortest list
    `_names_text` makes, none after the first of a request) so that the caller need not ask `coverage` (GH-4575):
    `Write 'daily/data/<name>'. Available parameters: ...`.
    """
    if isinstance(parameter, str):
        normalized = parameter
        for sep in POSSIBLE_SEPARATORS:
            normalized = normalized.replace(sep, "/")
        written = normalized.split("/")
    elif isinstance(parameter, (list, tuple)):
        # the routes and the tools hand a request over as its parts
        written = parameter
    else:
        return ""
    parts = [part for part in written if isinstance(part, str) and part.strip()]
    resolution = _find(metadata.resolutions, parts[0]) if len(parts) == 1 else None
    if not isinstance(resolution, ResolutionModel) or not resolution.datasets:
        return ""
    if len(resolution.datasets) != 1:
        return _form_of_bare_resolution_of_datasets(parts[0].strip(), resolution, listed=listed)
    dataset = resolution.datasets[0]
    names = _names_text("parameters", list(dataset), _NAMES_BUDGET if listed else 0, closest=False)
    return f". Write '{resolution.name}/{dataset.name}/<name>'.{names}"


def parse_parameters(
    parameters: _PARAMETER_TYPE,
    metadata: MetadataModel,
    on_unknown: Literal["raise", "warn"] = "raise",
) -> list[ParameterModel]:
    """Parse one parameter or a sequence of them into the provider's parameter models.

    A parameter the provider does not have, or one that is not shaped like a parameter at all, is
    refused with an `InvalidParameterError` naming every such entry with its close match and the
    names that would have matched, because returning less than was asked for without saying so is
    the answer a caller cannot see. With ``on_unknown="warn"`` each is logged as a warning instead
    and the others are still resolved and returned; only a request where nothing at all resolves
    fails then, which the caller raises. A part that is not a string, an enumeration member
    included, is a ``TypeError`` and does propagate: it says the caller passed the wrong kind of
    object rather than misspelled a name.
    """
    # a resolution is written once in the strings to write of the entries of a request (GH-4319)
    plan = _FORMS_PLAN.set(_FormsPlan())
    try:
        return _parse_parameters(parameters, metadata, on_unknown)
    finally:
        _FORMS_PLAN.reset(plan)


def _parse_parameters(
    parameters: _PARAMETER_TYPE,
    metadata: MetadataModel,
    on_unknown: Literal["raise", "warn"],
) -> list[ParameterModel]:
    """Read the entries of `parse_parameters`, with `_FORMS_PLAN` set."""
    check_on_unknown(on_unknown)
    entries = _entries(parameters)
    parameters_found = []
    seen = set()
    problems = []
    # the problems that are an unknown name, by their place in `problems`: said again, shorter, where together they
    # pass the limit of an error text (GH-4466)
    unknown: dict[int, ParameterSearch] = {}
    # the parameters of a resolution written alone are listed once, by the first
    bare_listed = False
    for parameter in entries:
        try:
            parameter_search = ParameterSearch.parse(parameter)
            try:
                found = metadata.search_parameter(parameter_search)
            except KeyError as e:
                unknown[len(problems)] = parameter_search
                problems.append(f"{parameter_search.concat()} not found in {metadata.name}: {e.args[0]}")
                continue
        except ValueError as e:
            # malformed, e.g. a trailing separator
            form = _form_of_bare_resolution(parameter, metadata, listed=not bare_listed)
            bare_listed = bare_listed or bool(form)
            problems.append(f"{parameter!r} could not be parsed as a parameter: {e.args[0]}{form}")
            continue
        for parameter_found in found:
            # requests commonly overlap e.g. a dataset and one of its parameters, which would
            # otherwise be queried and returned twice
            key = (
                parameter_found.dataset.resolution.name,
                parameter_found.dataset.name,
                parameter_found.name,
            )
            if key not in seen:
                seen.add(key)
                parameters_found.append(parameter_found)
    if problems and on_unknown == "raise":
        error = InvalidParameterError("; ".join(_fit_problems(problems, unknown, metadata)))
        error.resolved = bool(parameters_found)
        raise error
    # warned about once the whole request is read, so that a request with one bad entry among
    # others names all of them whichever way it goes on
    # each warning is a record of its own, so each says the strings to write whole (a resolution is written once in a
    # text, not once in all the records, GH-4319)
    for place, problem in enumerate(problems):
        said = problem
        if place in unknown:
            plan = _FORMS_PLAN.set(_FormsPlan())
            try:
                said = _problem_of(unknown[place], metadata, _NAMES_BUDGET, _HINTS_SHOWN) or problem
            finally:
                _FORMS_PLAN.reset(plan)
        log.warning(said)
    return parameters_found


def requested_by_kind(
    parameters: _PARAMETER_TYPE, metadata: MetadataModel
) -> tuple[frozenset[tuple[str, str]], frozenset[tuple[str, str, str]]]:
    """Tell which of what was asked for was a whole dataset and which a parameter by its name.

    A request for ``hourly/large`` is read as every parameter of the dataset, which ``parse_parameters`` returns as
    such: the flat list has lost that the caller named none of them. This keeps it, for what an answer says of a
    parameter nobody named (``parameter-without-rows``). Returns the ``(resolution, dataset)`` of each entry that was a
    dataset and the ``(resolution, dataset, name_original)`` of each that was a parameter, which one of a dataset also
    asked for whole stays. An entry that does not resolve is left out: ``parse_parameters`` has said what is wrong with
    it.
    """
    whole: set[tuple[str, str]] = set()
    named: set[tuple[str, str, str]] = set()
    for entry in _entries(parameters):
        try:
            search = ParameterSearch.parse(entry)
            found = metadata.search_parameter(search)
        except (ValueError, KeyError):
            continue
        for parameter in found:
            key = (parameter.dataset.resolution.name, parameter.dataset.name)
            if search.parameter is None:
                whole.add(key)
            else:
                named.add((*key, parameter.name_original))
    return frozenset(whole), frozenset(named)


def whole_datasets_kept(parameters: _PARAMETER_TYPE, metadata: MetadataModel) -> list[DatasetModel | ParameterModel]:
    """Resolve what was asked for as `parse_parameters` does, but keep an entry that was a dataset as that dataset.

    For a caller that hands the result to a request, which reads a ``DatasetModel`` as every parameter of the dataset
    and so gives the same parameters, and knows from it that none of them was named (`requested_by_kind`).
    """
    kept: list[DatasetModel | ParameterModel] = []
    for entry in _entries(parameters):
        try:
            search = ParameterSearch.parse(entry)
            found = metadata.search_parameter(search)
        except (ValueError, KeyError):
            continue
        if search.parameter is None:
            if found:
                kept.append(found[0].dataset)
        else:
            kept.extend(found)
    return kept


def group_parameters_by_dataset(
    parameters: Iterable[ParameterModel],
) -> list[tuple[DatasetModel, list[ParameterModel]]]:
    """Group parameters by the dataset they belong to, in order of first appearance.

    Not ``itertools.groupby``, which only groups *consecutive* items: ``parse_parameters`` keeps
    the order the caller asked in, so datasets interleaved across parameters -- say
    ``[daily/kl/temperature_air_mean_2m, daily/more_precip/..., daily/kl/precipitation_amount]`` --
    produce one group per run rather than one per dataset. Downstream that means a dataset fetched
    and parsed once per run instead of once, and, where the groups build a stations frame, one
    duplicated station row per extra run.

    Keyed on the resolution and dataset names rather than on the model, which defines ``__eq__``
    without ``__hash__`` and is therefore unhashable.
    """
    groups: dict[tuple[str, str], tuple[DatasetModel, list[ParameterModel]]] = {}
    for parameter in parameters:
        dataset = parameter.dataset
        key = (dataset.resolution.name, dataset.name)
        if key not in groups:
            groups[key] = (dataset, [])
        groups[key][1].append(parameter)
    return list(groups.values())
