# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""How a result is written out, shared by the command line, the REST API and MCP (GH-2635).

The command line used to render a result by itself and the REST API by itself, so the same request
was answered differently: with `with_metadata` the REST API reported the settings the values were
got with and the command line did not. Both render through `render` and `render_stations` now. This
module imports no web framework, so the command line can without the `restapi` extra.
"""

from __future__ import annotations

import functools
import json
from typing import TYPE_CHECKING, Annotated, Any, Literal, TypeAlias, TypeVar

from pydantic import BaseModel, ConfigDict, Field, WithJsonSchema

from wetterdienst.io.formats import is_image
from wetterdienst.metadata.resolution import Resolution
from wetterdienst.model.limits import Limit  # noqa: TC001, needed at runtime by pydantic
from wetterdienst.model.plausibility import CHECKS, Mode, forecast_note, hard_means
from wetterdienst.model.unit import UnitConverter
from wetterdienst.options import SkipThreshold, StationWindowEndBuffer  # noqa: TC001, needed at runtime by pydantic
from wetterdienst.ui.response_metadata import (
    ResponseMetadata,
    StationIdsMetadata,
    StatisticsMetadata,
    alerts_metadata,
    kostra_metadata,
    metadata_to_dict,
    parameter_infos,
    response_metadata,
    station_ids_metadata,
    statistics_metadata,
    storm_cells_metadata,
)
from wetterdienst.util.json_util import dumps_json

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence

    import polars as pl

    from wetterdienst.core.station_search import StationIdSearchResult
    from wetterdienst.model.group_statistics import StatisticsResult
    from wetterdienst.model.history import TimeseriesHistory
    from wetterdienst.model.result import (
        InterpolatedValuesResult,
        StationsResult,
        SummarizedValuesResult,
        ValuesResult,
    )
    from wetterdienst.options import Options
    from wetterdienst.provider.dwd.alerts.api import DwdWeatherAlertResult
    from wetterdienst.provider.dwd.kostra.api import DwdKostraResult
    from wetterdienst.provider.dwd.storm_cells.api import DwdStormCellsResult
    from wetterdienst.ui.core import (
        HistoryRequest,
        InterpolationRequest,
        StationsRequest,
        StatisticsRequest,
        SummaryRequest,
        ValuesRequest,
    )
    from wetterdienst.util.response_warnings import ResponseWarning

    _Request: TypeAlias = StationsRequest | ValuesRequest | InterpolationRequest | SummaryRequest | HistoryRequest


#: a radius, factor or gain, which the settings take as infinite or NaN too, written then as a string
_Unbounded = Annotated[
    float,
    WithJsonSchema(
        {"anyOf": [{"type": "number"}, {"type": "string", "enum": ["Infinity", "NaN"]}]}, mode="serialization"
    ),
]


# The settings a request to `/api/values`, `/api/interpolate` and `/api/summarize` is answered with,
# by the request field that sets each, and with the option of `Options` it sets as its validation alias. The REST
# API's one list of them: an endpoint takes these from its request (GH-2325), reports the ones it
# used with its metadata, and `/api/settings` reports the server's defaults for them (GH-2359), or
# what the query parameters it is given resolve to over those (GH-2383).
# Listed one by one rather than dumped from `Options`: the REST API names them its own way, and reports
# the unit targets and the resolution factors whole.
class _AppliedSettings(BaseModel):
    """The settings every one of the three endpoints is answered with."""

    # by name too, so that a report, which is written by name, reads back. A radius, factor or gain
    # the settings take as infinite is written as the string "Infinity", which JSON has no number for
    model_config = ConfigDict(extra="forbid", populate_by_name=True, ser_json_inf_nan="strings")

    humanize: bool = Field(validation_alias="humanize")
    convert_units: bool = Field(validation_alias="convert_units")
    unit_targets: dict[str, str] = Field(
        validation_alias="unit_targets",
        description="The unit values of each quantity are converted to, for every quantity, where `convert_units` "
        "is on; off, they come in the unit the source publishes.",
    )
    skip_empty: bool = Field(validation_alias="skip_empty")
    skip_threshold: SkipThreshold = Field(validation_alias="skip_threshold")
    skip_criteria: Literal["min", "mean", "max"] = Field(validation_alias="skip_criteria")
    drop_nulls: bool = Field(
        validation_alias="drop_nulls",
        description="Whether rows without a value are dropped. The wide shape, the server's or the request's, "
        "turns it off.",
    )


_STATION_WINDOW_END_BUFFER_DESCRIPTION = (
    "How many days after the end its catalogue publishes a station is still kept for the window of the request, "
    "for every resolution; 0 is the exact end. Null: the buffer of the resolution, two days up to daily, 62 for "
    "monthly and 732 for annual. The start is compared exactly."
)


class StationsSettings(BaseModel):
    """The settings of `/api/stations`: how the stations are chosen, as nothing is read from them."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    station_window_end_buffer: StationWindowEndBuffer | None = Field(
        validation_alias="station_window_end_buffer", description=_STATION_WINDOW_END_BUFFER_DESCRIPTION
    )


def _plausibility_setting(check: str) -> Any:  # noqa: ANN401
    """Make the setting that reports the mode of a plausibility check, set by the request field of the same name."""
    return Field(
        validation_alias=f"plausibility_{check}",
        description=f"The mode of the check `{check}`: `hard` {hard_means(check)}, `soft` keeps the value and flags it "
        f"(`suspect:{check}`). It is the mode as set: {forecast_note(check)}",
    )


class ValuesSettings(_AppliedSettings):
    """The settings of `/api/values`."""

    shape: Literal["long", "wide"] = Field(validation_alias="shape")
    station_window_end_buffer: StationWindowEndBuffer | None = Field(
        validation_alias="station_window_end_buffer", description=_STATION_WINDOW_END_BUFFER_DESCRIPTION
    )
    plausibility_range: Mode = _plausibility_setting("range")
    plausibility_elevation: Mode = _plausibility_setting("elevation")
    plausibility_stuck: Mode = _plausibility_setting("stuck")
    plausibility_consistency: Mode = _plausibility_setting("consistency")
    plausibility_floor: Mode = _plausibility_setting("floor")
    plausibility_limits: Mode = _plausibility_setting("limits")
    plausibility_source: Mode = _plausibility_setting("source")
    plausibility_step: Mode = _plausibility_setting("step")
    plausibility_relations: Mode = _plausibility_setting("relations")
    limits: dict[str, Limit] = Field(
        validation_alias="limits",
        description="The bounds set per parameter for the check `limits`, in the unit the values of the request come "
        "back in: `{name: [low, high]}`, a bound null for none. The server's, with the ones the request gave laid "
        "over them. Empty where none are set.",
    )


_STATION_DISTANCE_DESCRIPTION = (
    "The radius (km) set for a parameter by name, which applies at every resolution. A parameter it "
    "leaves out takes the homogeneous or the heterogeneous radius."
)
_STATION_DISTANCE_HETEROGENEOUS_DESCRIPTION = (
    "The radius (km) of a parameter that decorrelates fast, at hourly resolution: at another "
    "resolution it is multiplied by that resolution's factor."
)


class _GeoSettings(_AppliedSettings):
    """The settings `/api/interpolate` and `/api/summarize` share."""

    min_gain_of_value_pairs: _Unbounded = Field(validation_alias="geo_min_gain_of_value_pairs")
    num_additional_stations: int = Field(validation_alias="geo_num_additional_stations")
    # set by the server alone, as are the skipping of sparse stations and the dropping of nulls
    # here: neither request has a field for them, and the stations' values are read with them
    station_distance_resolution_factors: dict[str, _Unbounded] = Field(
        validation_alias="geo_station_distance_resolution_factors",
        description="The factor the heterogeneous radius is multiplied by, for every resolution. Set by the "
        "server alone.",
    )


class InterpolationSettings(_GeoSettings):
    """The settings of `/api/interpolate`."""

    # a summary has no such field: it takes the nearest station with data, so there is nothing for it to decide
    use_nearby_station_distance: _Unbounded | None = Field(validation_alias="geo_use_nearby_station_distance")
    interpolation_station_distance: dict[str, _Unbounded] = Field(
        validation_alias="geo_station_distance",
        description=_STATION_DISTANCE_DESCRIPTION,
    )
    interpolation_station_distance_homogeneous: _Unbounded = Field(validation_alias="geo_station_distance_homogeneous")
    interpolation_station_distance_heterogeneous: _Unbounded = Field(
        validation_alias="geo_station_distance_heterogeneous",
        description=_STATION_DISTANCE_HETEROGENEOUS_DESCRIPTION,
    )


class SummarySettings(_GeoSettings):
    """The settings of `/api/summarize`."""

    summary_station_distance: dict[str, _Unbounded] = Field(
        validation_alias="geo_station_distance",
        description=_STATION_DISTANCE_DESCRIPTION,
    )
    summary_station_distance_homogeneous: _Unbounded = Field(validation_alias="geo_station_distance_homogeneous")
    summary_station_distance_heterogeneous: _Unbounded = Field(
        validation_alias="geo_station_distance_heterogeneous",
        description=_STATION_DISTANCE_HETEROGENEOUS_DESCRIPTION,
    )


_M = TypeVar("_M", bound=_AppliedSettings)


def _applied_settings(model: type[_M], options: Options) -> _M:
    """Report `options` by the fields of `model`.

    The unit targets and the resolution factors hold only the entries that depart from
    wetterdienst's, and are reported whole: the unit of every quantity and the factor of every
    resolution. The per-parameter radii are reported as given, as `Options` dumps them, since a
    parameter they leave out takes one of the two radii reported next to them. `drop_nulls` is
    reported as in effect, which the wide shape turns off.
    """

    def unit_targets() -> dict[str, str]:
        converter = UnitConverter()
        converter.update_targets(options.unit_targets)
        return {quantity: unit.name for quantity, unit in converter.targets.items()}

    reported: dict[str, Callable[[], object]] = {
        # the modes are the checks of one option, reported one by one as they are set
        **{f"plausibility_{check}": functools.partial(options.plausibility.mode, check) for check in CHECKS},
        "unit_targets": unit_targets,
        "drop_nulls": lambda: options.drop_nulls_effective,
        "geo_station_distance": lambda: options.model_dump(include={"geo_station_distance"})["geo_station_distance"],
        "geo_station_distance_resolution_factors": lambda: {
            resolution.value: options.geo_station_distance_resolution_factor(resolution.value)
            for resolution in Resolution
        },
    }
    return model.model_validate(
        {
            option: reported[option]() if option in reported else getattr(options, option)
            for option in (str(field.validation_alias) for field in model.model_fields.values())
        },
    )


#: the most points a chart of the REST API draws, an image or a page (GH-3238): 100,000 points took 11 s and 1.3 GB
#: to draw, one chart after another. The library and the command line draw what they are given
MAX_IMAGE_POINTS = 100_000


def render_kwargs(
    request: StationsRequest | ValuesRequest | InterpolationRequest | SummaryRequest,
    *,
    max_side: int | None = None,
) -> dict[str, Any]:
    """Give the arguments of a result's `to_format` for what the request asks to have written.

    Not `with_stations`, which a listing of stations has no request field for: a request for values
    adds it (`render`).

    `max_side` is the largest side of a rendered chart that is let through, which the REST API sets
    and the command line, whose caller is at the keyboard, does not. Where it is set, a chart (an image or the
    page) of more than `MAX_IMAGE_POINTS` points is refused as well: a render of that many takes seconds and
    gigabytes of the one worker, and the page embeds every point.
    """
    kwargs: dict[str, Any] = {"fmt": request.format, "with_metadata": request.with_metadata}
    if request.format in ("json", "geojson"):
        kwargs["indent"] = request.pretty
    if is_image(request.format):
        kwargs["width"] = request.width
        kwargs["height"] = request.height
        kwargs["scale"] = request.scale
        if max_side is not None:
            kwargs["max_side"] = max_side
    if (is_image(request.format) or request.format == "html") and max_side is not None:
        kwargs["max_points"] = MAX_IMAGE_POINTS
    return kwargs


def _json_answer(
    data: dict[str, Any],
    request: _Request,
    metadata: ResponseMetadata,
    settings: _AppliedSettings | None = None,
) -> str:
    """Write the JSON of an answer: its `metadata` block, the `settings` they were got with, then the rest.

    The block is always there; the heavy parts of it, and the settings, are what `with_metadata` adds. A GeoJSON
    answer is a `FeatureCollection` whose first member is its `type` (RFC 7946 3.3), the block and the settings foreign
    members (RFC 7946 6.1) and the `features` the rest (GH-4891).
    """
    answer: dict[str, Any] = {}
    if "type" in data:
        answer["type"] = data["type"]
    answer["metadata"] = metadata_to_dict(metadata)
    if settings is not None:
        answer["settings"] = json.loads(settings.model_dump_json())
    answer.update({key: value for key, value in data.items() if key != "type"})
    fmt = getattr(request, "format", "json")
    return dumps_json(answer, indent=4 if request.pretty else None, ensure_ascii=fmt == "json")


def ndjson_line(value: Mapping[str, Any]) -> bytes:
    """Write one line of an NDJSON answer: compact JSON, UTF-8, a newline."""
    return dumps_json(value, ensure_ascii=False, separators=(",", ":")).encode() + b"\n"


def ndjson_head(metadata: ResponseMetadata, settings: _AppliedSettings | None = None) -> dict[str, Any]:
    """Give the first line of an NDJSON answer: the `metadata` block, and the `settings` beside it if there are any."""
    head: dict[str, Any] = {"metadata": metadata_to_dict(metadata)}
    if settings is not None:
        head["settings"] = json.loads(settings.model_dump_json())
    return head


def ndjson_end(
    stations: int,
    rows: int,
    warnings: Sequence[ResponseWarning],
    search: Mapping[str, Any] | None = None,
    *,
    matched: int | None = None,
) -> dict[str, Any]:
    """Give the content of the last line of an NDJSON answer: what was sent, and every warning raised on the way.

    `search` is what the row options searched, where a stream has them and could not say before its end. `matched`
    is the stations the selection found, for the answer of `stations`, whose counts say so (GH-4472).
    """
    counts = {"stations": stations}
    if matched is not None:
        counts["stations_matched"] = matched
    counts["rows"] = rows
    end: dict[str, Any] = {"counts": counts, "warnings": list(warnings)}
    if search is not None:
        end["search"] = dict(search)
    return end


def ndjson_refusal(request: StationsRequest | ValuesRequest) -> str | None:
    """Say why a request cannot be answered as NDJSON, None where it can.

    `sql_values` filters the whole answer as a frame, which a stream never holds, and `with_stations` lists the
    stations of the whole answer, which a stream does not know before its end.
    """
    if getattr(request, "sql_values", None):
        return (
            "sql_values filters the whole answer, which NDJSON never holds. Use format=json, geojson or csv, or leave "
            "sql_values out and filter the lines."
        )
    if getattr(request, "with_stations", False):
        return (
            "with_stations lists the stations of the whole answer, which NDJSON does not know before its end. Use "
            "format=json or geojson, or ask format=ndjson of stations for them."
        )
    return None


def _render_ndjson(
    rows: Sequence[Mapping[str, Any]],
    frame: pl.DataFrame,
    metadata: ResponseMetadata,
    settings: _AppliedSettings | None,
) -> str:
    """Write a whole answer as NDJSON, as the REST API streams it: the head, a line for each row, the end."""
    stations = frame.get_column("station_id").n_unique() if "station_id" in frame.columns else 0
    lines = [ndjson_line(ndjson_head(metadata, settings)), *(ndjson_line(row) for row in rows)]
    end = ndjson_end(stations, len(rows), metadata.warnings, matched=metadata.counts.stations_matched)
    lines.append(ndjson_line({"end": end}))
    return b"".join(lines).decode()


def render_stations(
    result: StationsResult,
    request: StationsRequest,
    *,
    max_side: int | None = None,
    metadata: ResponseMetadata | None = None,
) -> str | bytes:
    """Write a stations listing in the format the request names, the JSON formats with the `metadata` block.

    `metadata` is the block, where the caller has built it to put the same in the headers.
    """
    if request.format == "ndjson":
        metadata = metadata or response_metadata(result, request)
        return _render_ndjson(result.to_dict()["stations"], result.df, metadata, None)
    if request.format == "compact":
        return compact_stations(result, metadata_to_dict(metadata or response_metadata(result, request)))
    if request.format not in ("json", "geojson"):
        return result.to_format(**render_kwargs(request, max_side=max_side))
    metadata = metadata or response_metadata(result, request)
    data = result.to_dict() if request.format == "json" else result.to_ogc_feature_collection()
    return _json_answer(dict(data), request, metadata)


def compact_stations(result: StationsResult, block: Mapping[str, Any]) -> str:
    """Write a stations listing as compact text, with the `metadata` block as its JSON has it (GH-4513).

    The same grammar as `compact_values`: the table has the fields of the rows of the JSON (`result.to_dict()`), the
    header what its block says, with how the stations were selected and how many the selection matched.
    """
    from wetterdienst.io.compact import stations_text  # noqa: PLC0415

    return stations_text(block, result.to_dict()["stations"])


def render(
    result: ValuesResult | InterpolatedValuesResult | SummarizedValuesResult,
    request: ValuesRequest | InterpolationRequest | SummaryRequest,
    applied: type[_AppliedSettings],
    options: Options,
    *,
    max_side: int | None = None,
    metadata: ResponseMetadata | None = None,
) -> str | bytes:
    """Render a result in the format the request names, the JSON formats with the `metadata` block.

    With `with_metadata` the block holds its heavy parts too and the settings `applied` go next to it. The
    rest is written as `to_json` and `to_geojson` write it. `metadata` is the block, where the caller has
    built it to put the same in the headers.
    """
    if request.format == "ndjson":
        metadata = metadata or response_metadata(result, request)
        settings = _applied_settings(applied, options) if request.with_metadata else None
        return _render_ndjson(result.to_dict()["values"], result.df, metadata, settings)
    if request.format == "compact":
        metadata = metadata or response_metadata(result, request)
        settings = _applied_settings(applied, options) if request.with_metadata else None
        # the format is offered by `values`, `interpolate` and `summarize`: the request that names it is one of them
        from wetterdienst.model.result import InterpolatedValuesResult, SummarizedValuesResult  # noqa: PLC0415

        if isinstance(result, InterpolatedValuesResult | SummarizedValuesResult):
            return render_compact_estimate(result, metadata, settings)
        return render_compact_values(result, metadata, settings)
    if request.format not in ("json", "geojson"):
        kwargs: dict[str, Any] = {**render_kwargs(request, max_side=max_side), "with_stations": request.with_stations}
        return result.to_format(**kwargs)
    metadata = metadata or response_metadata(result, request)
    if request.format == "json":
        data: dict[str, Any] = dict(result.to_dict(with_stations=request.with_stations))
    else:
        data = dict(result.to_ogc_feature_collection())
    settings = _applied_settings(applied, options) if request.with_metadata else None
    return _json_answer(data, request, metadata, settings)


def compact_values(result: ValuesResult, block: Mapping[str, Any], *, settings: _AppliedSettings | None = None) -> str:
    """Write a values result as compact text, with the `metadata` block as its JSON has it (`metadata_to_dict`).

    The units of the column lines are the block's `parameters` where `with_metadata` made it have them, else those of
    the result's parameters (`parameter_infos`): the compact format always carries them. `settings` are what the
    values were read with, written where `with_metadata` asks for them.
    """
    from wetterdienst.io.compact import values_text  # noqa: PLC0415

    parameters = block.get("parameters") or [info.model_dump(mode="json") for info in parameter_infos(result.stations)]
    return values_text(
        block,
        result._long_frame(),  # noqa: SLF001
        result.df_stations.to_dicts(),
        parameters,
        settings=json.loads(settings.model_dump_json()) if settings is not None else None,
    )


def render_compact_values(
    result: ValuesResult, metadata: ResponseMetadata, settings: _AppliedSettings | None = None
) -> str:
    """Write a values result as compact text, the header of it the `metadata` block of the answer."""
    return compact_values(result, metadata_to_dict(metadata), settings=settings)


def compact_estimate(
    result: InterpolatedValuesResult | SummarizedValuesResult,
    block: Mapping[str, Any],
    *,
    settings: _AppliedSettings | None = None,
) -> str:
    """Write an interpolation or a summary as compact text, with the `metadata` block as its JSON has it (GH-4513).

    The same grammar as `compact_values`, with the stations the estimate was made from (their distance from the point)
    and the basis of each reading in place of its quality flags. `settings` are what it was made with, the distances
    among them, where `with_metadata` asks for them.
    """
    from wetterdienst.io.compact import estimate_text  # noqa: PLC0415
    from wetterdienst.model.result import InterpolatedValuesResult  # noqa: PLC0415

    parameters = block.get("parameters") or [info.model_dump(mode="json") for info in parameter_infos(result.stations)]
    return estimate_text(
        block,
        result.df,
        result.df_stations.to_dicts(),
        parameters,
        tool="interpolate" if isinstance(result, InterpolatedValuesResult) else "summarize",
        latlon=result.latlon,
        settings=json.loads(settings.model_dump_json()) if settings is not None else None,
    )


def render_compact_estimate(
    result: InterpolatedValuesResult | SummarizedValuesResult,
    metadata: ResponseMetadata,
    settings: _AppliedSettings | None = None,
) -> str:
    """Write an estimate as compact text, the header of it the `metadata` block of the answer."""
    return compact_estimate(result, metadata_to_dict(metadata), settings=settings)


def compact_history(block: Mapping[str, Any], answer: Mapping[str, Any]) -> str:
    """Write the histories of an answer as compact text, with the `metadata` block as its JSON has it (GH-4622).

    The same grammar as `compact_values`: which histories the answer holds, and a table for each section of them with
    a row for each record; the stations of the request where `with_stations` asked for them; the header what the block
    says (`history_document`). `answer` is what `TimeseriesHistory.to_dict()` gives.
    """
    from wetterdienst.io.compact import history_text  # noqa: PLC0415

    return history_text(block, answer["histories"], answer.get("stations"))


def render_history(
    stations: StationsResult,
    history: TimeseriesHistory,
    request: HistoryRequest,
    *,
    metadata: ResponseMetadata | None = None,
    budgeted: bool = False,
) -> tuple[str, ResponseMetadata]:
    """Collect the history of the stations and write it in the format asked for, with the `metadata` block.

    JSON is `{"metadata": ..., "histories": [...]}`; compact is the text of `io.compact` (a table for each section, the
    block as its header). The block is given back too. A tool's answer, in either format, is `budgeted`: cut to the
    budget by whole sections, then whole histories, with a note in its block (`ui.budget.fit_history`, GH-4622); the
    answers of REST, the command line and Python are not.
    """
    answer = history.to_dict(with_metadata=False, with_stations=request.with_stations, sections=request.sections)
    metadata = metadata or response_metadata(stations, request, rows=len(answer["histories"]))

    def write(cut: Mapping[str, Any], block: ResponseMetadata) -> str:
        if request.format == "compact":
            return compact_history(metadata_to_dict(block), cut)
        return _json_answer(dict(cut), request, block)

    content = write(answer, metadata)
    if budgeted:
        from wetterdienst.ui.budget import fit_history  # noqa: PLC0415

        return fit_history(answer, request.format, content, metadata, write)
    return content, metadata


def compact_issues(issues: Sequence[str], block: Mapping[str, Any]) -> str:
    """Write the runs of a forecast network as compact text, with the `metadata` block as its JSON has it (GH-4622).

    The grammar of `values`: the header says whose the data is, which station the runs were asked for, what was done
    and the warnings, the table `issues` is a row for each run (`issues_document`).
    """
    from wetterdienst.io.compact import issues_text  # noqa: PLC0415

    return issues_text(block, issues)


def render_issues(issues: list[str], metadata: ResponseMetadata, *, fmt: str = "json", pretty: bool = False) -> str:
    """Write the issue times of a forecast network in the format asked for.

    JSON is `{"metadata": ..., "issues": [...]}`; compact is the text of `io.compact` (the block as its header, the runs
    as a table). The two carry the same block, and neither is cut: no answer of `issues` comes near a tool's budget.
    """
    block = metadata_to_dict(metadata)
    if fmt == "compact":
        return compact_issues(issues, block)
    answer = {"metadata": block, "issues": issues}
    return dumps_json(answer, indent=4 if pretty else None)


def compact_alerts(result: DwdWeatherAlertResult, block: Mapping[str, Any]) -> str:
    """Write the warnings as compact text, with the `metadata` block as its JSON has it (GH-4622).

    The header says what was asked (the result knows its granularity, language, point and name), which snapshot it is
    of and what the block says; the table `alerts` is a row for each warning, and the areas, parameters, translations
    and polygon of each warning that has any are tables keyed by its row (`alerts_document`).
    """
    from wetterdienst.io.compact import alerts_text  # noqa: PLC0415

    asked = {
        "granularity": result.granularity.value,
        "language": result.language.value,
        "latitude": result.latitude,
        "longitude": result.longitude,
        "name": result.name,
        "timestamp": result.timestamp.isoformat() if result.timestamp is not None else None,
    }
    if result.no_alerts_for_place and not any(w["code"] == "no-alerts-for-place" for w in block["warnings"]):
        # told to the response by the REST API and the command line, which the library has none of: the result says it
        block = {
            **block,
            "warnings": [*block["warnings"], {"code": "no-alerts-for-place", "message": result.no_alerts_for_place}],
        }
    return alerts_text(block, result.to_dict(), asked)


def render_alerts(
    result: DwdWeatherAlertResult,
    fmt: str,
    *,
    pretty: bool = False,
    metadata: ResponseMetadata | None = None,
) -> tuple[str, ResponseMetadata]:
    """Write the warnings in the format asked for, the JSON formats with the `metadata` block, which is given back too.

    `metadata` is the block, where the caller has built it (a tool's answer cut to the budget carries its note).

    A GeoJSON `FeatureCollection` holds the block as a foreign member (RFC 7946 6.1) next to its `snapshot`; CSV has no
    place for it, so a CSV answer carries it in the headers alone (`response_headers`). The compact text is that of
    `io.compact` (the block as its header, the warnings as a table).
    """
    from wetterdienst.provider.dwd.alerts import DwdWeatherAlertRequest  # noqa: PLC0415

    metadata = metadata or alerts_metadata(DwdWeatherAlertRequest, result.df.height, result.data_updated_at)
    if fmt == "csv":
        return result.to_csv(), metadata
    if fmt == "compact":
        return compact_alerts(result, metadata_to_dict(metadata)), metadata
    data = result.to_dict() if fmt == "json" else result.to_ogc_feature_collection()
    head = {"type": data.pop("type")} if fmt == "geojson" else {}
    answer = {**head, "metadata": metadata_to_dict(metadata), **data}
    return dumps_json(answer, indent=4 if pretty else None, ensure_ascii=False), metadata


def compact_storm_cells(result: DwdStormCellsResult, block: ResponseMetadata) -> str:
    """Write the thunderstorm cells as compact text, with the block as its JSON has it (GH-4622).

    The grammar of `values` and `stations`: the header says what the block says and the scan the cells are of, the
    cells are the table `cells` and their forecast positions the table `track` (`storm_cells_document`).
    """
    from wetterdienst.io.compact import storm_cells_text  # noqa: PLC0415

    return storm_cells_text(metadata_to_dict(block), result.to_dict())


def render_storm_cells(
    result: DwdStormCellsResult,
    fmt: str,
    *,
    pretty: bool = False,
    metadata: ResponseMetadata | None = None,
) -> tuple[str, ResponseMetadata]:
    """Write the thunderstorm cells in the format asked for, the JSON formats with the `metadata` block.

    A GeoJSON `FeatureCollection` holds the block as a foreign member (RFC 7946 6.1) next to its `reference_time`; CSV
    has no place for it, so a CSV answer carries it in the headers alone (`response_headers`); compact is the text of
    `io.compact` (the cells and their tracks as two tables, the block as its header). `metadata` is the block, where the
    caller has built it (a tool's answer cut to the budget carries its note, `ui.budget.fit_storm_cells`).
    """
    from wetterdienst.provider.dwd.storm_cells import DwdStormCellsRequest  # noqa: PLC0415

    metadata = metadata or storm_cells_metadata(DwdStormCellsRequest, result.df.height, result.data_updated_at)
    if fmt == "csv":
        return result.to_csv(), metadata
    if fmt == "compact":
        return compact_storm_cells(result, metadata), metadata
    data = result.to_dict() if fmt == "json" else result.to_ogc_feature_collection()
    head = {"type": data.pop("type")} if fmt == "geojson" else {}
    answer = {**head, "metadata": metadata_to_dict(metadata), **data}
    return dumps_json(answer, indent=4 if pretty else None, ensure_ascii=False), metadata


def compact_kostra(result: DwdKostraResult, block: Mapping[str, Any]) -> str:
    """Write the KOSTRA table of a cell as compact text, with the `metadata` block as its JSON has it (GH-4622).

    The grammar of `values`: the header says whose the data is, which version and cell, what was done and the warnings,
    the table `values` is a row for each duration and return period (`kostra_document`).
    """
    from wetterdienst.io.compact import kostra_text  # noqa: PLC0415

    return kostra_text(block, result.to_dict())


def render_kostra(result: DwdKostraResult, fmt: str, *, pretty: bool = False) -> tuple[str, ResponseMetadata]:
    """Write the KOSTRA table of a cell in the format asked for, JSON with the `metadata` block.

    JSON is `{"metadata": ..., "version": ..., "edition": ..., "cell": {...}, "values": [...]}`; compact is the text of
    `io.compact` (the block, the version and the cell as its header, the table of values); CSV is the table alone,
    with no place for the cell or the block, so a CSV answer carries the block in the headers (`response_headers`).
    """
    metadata = kostra_metadata(result)
    if fmt == "csv":
        return result.to_csv(), metadata
    if fmt == "compact":
        return compact_kostra(result, metadata_to_dict(metadata)), metadata
    answer = {"metadata": metadata_to_dict(metadata), **result.to_dict()}
    return dumps_json(answer, indent=4 if pretty else None, ensure_ascii=False), metadata


def compact_statistics(result: StatisticsResult, block: Mapping[str, Any]) -> str:
    """Write the statistics as compact text, with the `metadata` block as its JSON has it (GH-4513).

    The same grammar as `compact_values`: the groups of each parameter are a table with the station in a column, the
    series with what was searched of each and the statistics over their groups are two more, the header what the block
    says, with the options as read and the totals (`statistics_document`).
    """
    from wetterdienst.io.compact import statistics_text  # noqa: PLC0415

    return statistics_text(block, result.series_dicts())


def render_statistics(
    result: StatisticsResult, request: StatisticsRequest, *, metadata: StatisticsMetadata | None = None
) -> tuple[str, StatisticsMetadata]:
    """Write the statistics in the format the request names, JSON with the `metadata` block, which is given back too.

    JSON is `{"metadata": ..., "series": [...]}`, each series with its report, the statistics over its groups and its
    groups; compact is the text of `io.compact` (a table of groups for each parameter, the block as its header); CSV is
    one row per group with the identity of its series in front, with no place for the block, so it
    travels in the headers (`response_headers`); NDJSON is the block, a line for each group, then the `end` line with
    the counts, the warnings and the series without their groups. `metadata` is the block, where the caller has built
    it (a tool's answer cut to the budget carries its note).
    """
    metadata = metadata or statistics_metadata(result, provider=request.provider, network=request.network)
    if request.format == "csv":
        return result.to_csv(), metadata
    if request.format == "compact":
        return compact_statistics(result, metadata_to_dict(metadata)), metadata
    if request.format == "ndjson":
        end = ndjson_end(metadata.counts.stations, metadata.counts.rows, metadata.warnings)
        end["series"] = result.series_dicts(groups=False)
        head = ndjson_line({"metadata": metadata_to_dict(metadata)}).decode()
        return head + result.groups_ndjson() + ndjson_line({"end": end}).decode(), metadata
    series = result.series_dicts()
    answer = {"metadata": metadata_to_dict(metadata), "series": series}
    return dumps_json(answer, indent=4 if request.pretty else None, ensure_ascii=False), metadata


def compact_station_ids(result: StationIdSearchResult, block: StationIdsMetadata) -> str:
    """Write the stations a search for an id found as compact text, with the block as its JSON has it (GH-4622).

    The grammar of `stations` and of `providers`: the stations are the `stations` table, the providers that have one and
    their licences two more, the networks that were asked a fourth (`searched`), the header what was asked, what was
    done and the warnings (`station_ids_document`).
    """
    from wetterdienst.io.compact import station_ids_text  # noqa: PLC0415

    return station_ids_text(block.model_dump(mode="json"), result.to_dict())


def render_station_ids(
    result: StationIdSearchResult, fmt: str, *, pretty: bool = False
) -> tuple[str, StationIdsMetadata]:
    """Write the stations a search for a WMO, WIGOS or ICAO id found in the format asked for, JSON with the block.

    JSON is `{"metadata": ..., "stations": [...]}`, one entry for each row; compact is the text of `io.compact` (the
    stations and the networks asked as tables, the block as its header); CSV is the table alone, with no place for the
    block, so a CSV answer carries it in the headers (`station_ids_headers`).
    """
    metadata = station_ids_metadata(result)
    if fmt == "csv":
        return result.df.write_csv(), metadata
    if fmt == "compact":
        return compact_station_ids(result, metadata), metadata
    answer = {"metadata": metadata.model_dump(mode="json"), "stations": result.to_dict()}
    return dumps_json(answer, indent=4 if pretty else None, ensure_ascii=False), metadata
