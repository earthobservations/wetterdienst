# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Result classes for timeseries data."""

from __future__ import annotations

import math
import typing
from dataclasses import dataclass, field, fields, replace
from datetime import datetime
from enum import Enum
from functools import update_wrapper
from typing import (
    TYPE_CHECKING,
    Annotated,
    Any,
    ClassVar,
    Generic,
    Literal,
    NotRequired,
    Protocol,
    Self,
    TypeVar,
    cast,
    runtime_checkable,
)

import polars as pl
from pydantic import ConfigDict, Field, with_config

# not `typing.TypedDict`: pydantic refuses that as a response model on Python below 3.12
from typing_extensions import TypedDict

from wetterdienst.exceptions import ExportRefusedError, NoStationPositionsError, UnknownFormatError
from wetterdienst.io import charts
from wetterdienst.io.charts import DEFAULT_HEIGHT, DEFAULT_WIDTH
from wetterdienst.io.export import (
    ExportMixin,
    chart_to_html,
    check_image_points,
    check_image_size,
    render_data_format,
    render_image,
    require_vl_convert,
)
from wetterdienst.io.formats import is_image, names_of
from wetterdienst.model.processing_note import processing_note
from wetterdienst.model.unit import UnitConverter
from wetterdienst.model.util import create_station_id_from_string, filter_by_date
from wetterdienst.util.datetime import format_timestamp, timestamps_to_string
from wetterdienst.util.json_util import dumps_json, json_indent
from wetterdienst.util.response_warnings import ResponseWarning, records_warnings, warnings_of

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Mapping, Sequence
    from collections.abc import Set as AbstractSet
    from types import FunctionType

    import altair as alt

    from wetterdienst import Settings
    from wetterdienst.model.group_statistics import StatisticsResult
    from wetterdienst.model.history import History, TimeseriesHistory
    from wetterdienst.model.metadata import DatasetModel, LicenseModel, ParameterModel, ProviderTerms
    from wetterdienst.model.request import TimeseriesRequest
    from wetterdienst.model.row_selection import Searched
    from wetterdienst.model.unit import Unit
    from wetterdienst.model.values import TimeseriesValues
    from wetterdienst.options import Options


class StationsFilter(Enum):
    """Enumeration for stations filter.

    This should help determine why only a subset of stations was returned.
    """

    ALL = "all"
    BY_STATION_ID = "by_station_id"
    BY_NAME = "by_name"
    BY_REGION = "by_region"
    BY_WMO_ID = "by_wmo_id"
    BY_WIGOS_ID = "by_wigos_id"
    BY_ICAO_ID = "by_icao_id"
    BY_RANK = "by_rank"
    BY_DISTANCE = "by_distance"
    BY_BBOX = "by_bbox"
    BY_SQL = "by_sql"


#: a timestamp as an answer writes it: ISO 8601 in UTC, to the microsecond, with its offset (`format_timestamp`:
#: `2026-07-01T00:00:00.000000+00:00`). A string, which the document declares a `date-time` so that a client generated
#: from it can read it as a date and no more: the JSON has no date type (GH-4892)
Timestamp = Annotated[str, Field(json_schema_extra={"format": "date-time"})]


# return types of StationsResult output formats
class _License(TypedDict):
    """Type definition for the terms a provider publishes its data under."""

    spdx_id: str | None
    name: str
    url: str


class _DatasetDoi(TypedDict):
    """The DOI a provider states for citing one of the datasets asked for."""

    resolution: str
    dataset: str
    doi: str


class _Provider(TypedDict):
    """Type definition for provider metadata."""

    name_local: str
    name_english: str
    country: str
    copyright: str
    url: str
    # null where the provider states no terms, or asks for no credit
    license: _License | None
    attribution: str | None
    # only where a dataset asked for has one
    dataset_dois: NotRequired[list[_DatasetDoi]]


class _Producer(TypedDict):
    """Type definition for producer metadata."""

    name: str
    version: str
    repository: str
    documentation: str
    doi: str


class _Metadata(TypedDict):
    """Type definition for metadata."""

    provider: _Provider
    producer: _Producer
    #: when the source says the data was last updated, in UTC, in the library's timestamp format; null where it
    #: states none, for a list of stations and for a history (GH-2567)
    data_updated_at: Timestamp | None
    #: what wetterdienst did to the data: reshaped, units converted, and for an interpolation and a summary, that the
    #: values were selected or calculated from the readings (GH-2567)
    processing_note: str


class _ResultMetadata(_Metadata):
    """The `metadata` block that `with_metadata` adds to a result: the block of a REST answer (GH-4895).

    The members of the library's `provider`, `producer`, `data_updated_at` and `processing_note`, and those the REST
    API's block has besides: the version of the API and of the block, when the answer was made, the request as it was
    resolved, the counts, the coordinate reference system and the `warnings` of the answer. With `with_metadata` the
    block also has `parameters` (the unit of each and what its value is relative to) and `quality`; a result of a
    `rows` option or of `statistics` has `search`. Built by `wetterdienst.ui.response_metadata`, the one place that
    writes it, so what a Python caller reads is what a REST client reads for the same request.
    """

    api_version: str
    schema_version: str
    retrieved_at: Timestamp
    request: dict[str, Any]
    counts: dict[str, Any]
    crs: dict[str, Any]
    warnings: list[ResponseWarning]
    search: NotRequired[dict[str, Any]]
    parameters: NotRequired[list[dict[str, Any]]]
    quality: NotRequired[dict[str, Any]]


# Extra keys are allowed so the schema admits the station columns a provider adds to the core ones,
# such as `climate_id`; they differ per provider, so they are not declared one by one.
@with_config(ConfigDict(extra="allow"))
class _StationColumns(TypedDict):
    """The columns every station row has."""

    resolution: str
    dataset: str
    station_id: str
    start_timestamp: Timestamp | None
    end_timestamp: Timestamp | None
    # null where the provider gives a station no position, elevation or name
    latitude: float | None
    longitude: float | None
    elevation: float | None
    name: str | None
    region: str | None
    # null where the provider publishes none; each in one notation (`wetterdienst.model.station_ids`)
    wmo_id: str | None
    wigos_id: str | None
    icao_id: str | None


class _Station(_StationColumns):
    """Type definition for station."""

    distance: NotRequired[
        Annotated[
            float,
            Field(description="km from the point, there only where the stations were selected by `rank` or `distance`"),
        ]
    ]


class _EstimateStation(_StationColumns):
    """A station an interpolation or a summary was made from: the station, and where it stands against the point."""

    distance: float
    # null where no elevation was asked about, or the station has none
    elevation_difference: float | None


class _StationsDictBody(TypedDict):
    """The members of `_StationsDict` other than `metadata`."""

    stations: list[_Station]


class _StationsDict(_StationsDictBody):
    """Type definition for dictionary of stations."""

    metadata: NotRequired[_ResultMetadata]


# open to extra keys: a feature also carries the station columns its provider declares beyond these,
# such as ECCC's climate_id, and the served OpenAPI schema says so
@with_config(ConfigDict(extra="allow"))
class _OgcFeatureProperties(TypedDict):
    """Type definition for OGC feature properties."""

    resolution: str
    # null on a values feature of a resolution the wide shape merged several datasets into
    dataset: str | None
    station_id: str
    name: str | None
    region: str | None
    start_timestamp: Timestamp | None
    end_timestamp: Timestamp | None
    # the identifiers the station may have besides its id: null where the provider publishes none, each in one
    # notation (`wetterdienst.model.station_ids`)
    wmo_id: str | None
    wigos_id: str | None
    icao_id: str | None


class _OgcFeatureGeometry(TypedDict):
    """Type definition for OGC feature geometry."""

    type: Literal["Point"]
    coordinates: list[float]


class _StationsOgcFeature(TypedDict):
    """Type definition for OGC feature of stations."""

    type: Literal["Feature"]
    properties: _OgcFeatureProperties
    # null for a station without a position: RFC 7946 3.2 writes an unlocated feature that way
    geometry: _OgcFeatureGeometry | None


class _StationsOgcFeatureCollectionBody(TypedDict):
    """The members of `_StationsOgcFeatureCollection` but `metadata` (RFC 7946)."""

    type: Literal["FeatureCollection"]
    features: list[_StationsOgcFeature]


class _StationsOgcFeatureCollection(_StationsOgcFeatureCollectionBody):
    """Type definition for OGC feature collection of stations."""

    metadata: NotRequired[_ResultMetadata]


class _ProviderTerms(Protocol):
    """What a network says of its provider: a metadata model has it, and so does a standalone network."""

    name_local: str
    name_english: str
    country: str
    country_code: str | None
    copyright: str
    url: str
    license: LicenseModel | None
    attribution: str | None


def describe_producer() -> _Producer:
    """Give the `producer` block of an answer: this library, its version and where it is documented."""
    from wetterdienst import Info  # noqa: PLC0415

    info = Info()
    return {
        "name": info.name,
        "version": info.version,
        "repository": info.repository,
        "documentation": info.documentation,
        "doi": "10.5281/zenodo.3960624",
    }


def describe_provider(
    terms: _ProviderTerms | ProviderTerms,
    data_updated_at: datetime | None = None,
    *,
    derived: bool = False,
    calculated: str | None = None,
    image_note: str | None = None,
    datasets: Iterable[DatasetModel] = (),
) -> _Metadata:
    """Give the `provider` and `producer` blocks of an answer: who published the data, under which terms, and us.

    And `data_updated_at`, the date the source states for the data, where the answer has one, and the
    `processing_note` that says what wetterdienst did to it, with `derived` for values that were selected or calculated
    (GH-2567); `calculated` adds the sentence of numbers calculated from them besides, and `image_note` what the note
    says of an image drawn from them. `datasets` are the ones asked for: `provider.dataset_dois` names those that the
    provider states a DOI for.
    """
    block: _Metadata = {
        "provider": {
            "name_local": terms.name_local,
            "name_english": terms.name_english,
            "country": terms.country,
            "copyright": terms.copyright,
            "url": terms.url,
            "license": cast("_License", terms.license.model_dump()) if terms.license else None,
            "attribution": terms.attribution,
        },
        "producer": describe_producer(),
        "data_updated_at": None if data_updated_at is None else format_timestamp(data_updated_at),
        "processing_note": processing_note(derived=derived, calculated=calculated, image_note=image_note),
    }
    dois: dict[tuple[str, str], str] = {(d.resolution.name, d.name): d.doi for d in datasets if d.doi}
    if dois:
        block["provider"]["dataset_dois"] = [
            {"resolution": resolution, "dataset": dataset, "doi": doi} for (resolution, dataset), doi in dois.items()
        ]
    return block


class _CalledMethod:
    """A method of a result that used to be a property, which refuses to be read as one.

    `stations.values.all()` read like an attribute and was a factory, building a new downloader on
    every access. The method it is now would answer `stations.values.all` with Python's "'method'
    object has no attribute 'all'", which says nothing of what to write instead.
    """

    def __init__(self, bound: Callable[..., object], owner: str, name: str) -> None:
        self._bound = bound
        self._owner = owner
        self._name = name
        update_wrapper(self, bound)

    def __call__(self, *args: object, **kwargs: object) -> object:
        """Call the method."""
        return self._bound(*args, **kwargs)

    def __repr__(self) -> str:
        """Show the bound method it stands for."""
        return repr(self._bound)

    @property
    def __self__(self) -> object:
        """Name the result the method is bound to, as a bound method does."""
        return getattr(self._bound, "__self__", None)

    @property
    def __func__(self) -> object:
        """Name the function the method is made of, as a bound method does."""
        return getattr(self._bound, "__func__", None)

    def __getattr__(self, attr: str) -> object:
        """Refuse the attribute of what the method returns, naming the call that gets there."""
        # a dunder is looked up by Python and by tools that inspect a callable, which is no mistake
        if attr.startswith("__"):
            raise AttributeError(attr)
        msg = f"{self._owner}.{self._name} is a method, not an attribute: write {self._name}().{attr}"
        raise AttributeError(msg)


class _FactoryMethod:
    """Descriptor that hands out a method as `_CalledMethod`, and the function itself on the class."""

    def __init__(self, func: FunctionType) -> None:
        self._func = func
        self._name = func.__name__
        self.__doc__ = func.__doc__

    def __get__(self, instance: object, owner: type | None = None) -> object:
        """Bind the method to the result it is read from."""
        if instance is None:
            return self._func
        return _CalledMethod(self._func.__get__(instance, owner), type(instance).__name__, self._name)


_MethodT = TypeVar("_MethodT", bound="Callable[..., object]")


def _factory_method(func: _MethodT) -> _MethodT:
    """Mark a method that builds a new object per call, so that reading it as an attribute says what to write."""
    # a type checker reads the method it was given: the descriptor only changes what a mistaken read says
    return cast("_MethodT", _FactoryMethod(cast("FunctionType", func)))


def _metadata_of(
    stations: StationsResult, data_updated_at: datetime | None = None, *, derived: bool = False
) -> _Metadata:
    """Get the library's part of the ``metadata`` block: the provider, the producer, the date and the note.

    It is the ``{"provider": {...}, "producer": {...}, "data_updated_at": ..., "processing_note": ...}`` members the
    block of a REST answer starts with, which `ui.response_metadata` completes (GH-4895). The provider's part is
    ``request.metadata`` (a `MetadataModel`) as a dictionary, the producer's is ``Info()`` and the library's DOI, and
    ``data_updated_at`` is the date the source states for the data (the result's own, null where there is none).
    A caller who wants the provider's metadata as an object reads ``stations.request.metadata``. ``derived`` is for
    the values of an interpolation or a summary, which the block's ``processing_note`` then says are calculated.
    """
    return describe_provider(
        stations.request.metadata,
        data_updated_at,
        derived=derived,
        datasets=[parameter.dataset for parameter in cast("list[ParameterModel]", stations.request.parameters)],
    )


def _result_block(result: object) -> _ResultMetadata:
    """Give the `metadata` block that `with_metadata` adds to a result: the one of the REST API, heavy parts included.

    Built where the REST API builds it (`io.file_metadata.metadata_block`), from what the result holds: its
    stations, its window, its counts and its `warnings` (those of the response still going on where there is one).

    Raises:
        ExportRefusedError: The result is of a request that the registry of `Wetterdienst` does not name, so there is
            no provider and network to describe.

    """
    from wetterdienst.io.file_metadata import metadata_block  # noqa: PLC0415

    block = metadata_block(cast("Any", result), heavy=True)
    if block is None:
        msg = (
            f"{type(result).__name__} has no provider to describe, so it has no `metadata` block; with_metadata needs "
            "the result of a request that the registry of Wetterdienst names"
        )
        raise ExportRefusedError(msg)
    return cast("_ResultMetadata", block)


def _is_finite(value: float | None) -> bool:
    """Tell whether a coordinate is a number JSON has: not null, not NaN, not an infinity."""
    return value is not None and math.isfinite(value)


def _same(left: object, right: object) -> bool:
    """Compare two fields of a result: frames by their columns and values, the rest by ``==``."""
    if isinstance(left, pl.DataFrame) or isinstance(right, pl.DataFrame):
        return (
            isinstance(left, pl.DataFrame)
            and isinstance(right, pl.DataFrame)
            and left.schema == right.schema
            and left.equals(right)
        )
    return bool(left == right)


def _equal_by_fields(self: object, other: object) -> bool:
    """Say whether two dataclasses of one class are equal in every compared field, frames by what they hold."""
    if type(other) is not type(self):
        return NotImplemented
    return all(_same(getattr(self, f.name), getattr(other, f.name)) for f in fields(cast("Any", self)) if f.compare)


class _EqualByFields:
    """Make the results compare by what they hold, and keep them unhashable.

    Two results are equal when they are of the same class and every field of the dataclass is equal, but the `warnings`
    (`compare=False`: what was said while a result was made is no part of what it holds): a
    frame (``df``, ``_df_all``) when it has the same columns, dtypes, rows in the same order and values
    (a null equals a null, a NaN a NaN), the request and the other fields by their own ``==``. The
    generated ``__eq__`` of a dataclass compares the fields as a tuple, which asks polars for the truth
    value of a frame and fails (GH-3037). A result of another class is not equal, a subclass included.

    A result holds frames and is unhashable, as a frame is: ``hash(result)`` is a ``TypeError``, and a
    result cannot be a key or a member of a set.
    """

    __hash__: ClassVar[None] = None

    def __eq__(self, other: object) -> bool:
        """Compare with another result by its fields."""
        return _equal_by_fields(self, other)


def _draw_chart(
    chart: alt.TopLevelMixin,
    fmt: str,
    *,
    width: int | None,
    height: int | None,
    scale: float | None,
    max_side: int | None,
    max_points: int | None = None,
) -> bytes | str:
    """Write a chart in a format of the registry: the html page, or an image drawn by vl-convert.

    The size of an image, as it will be drawn, and then its points are checked first, before anything is drawn, and
    the `plotting` extra is asked for.
    """
    if fmt == "html":
        check_image_points(chart, max_points)
        return chart_to_html(chart)
    if is_image(fmt):
        check_image_size(chart, width, height, scale, max_side)
        check_image_points(chart, max_points)
        require_vl_convert()
        return render_image(chart, fmt, width=width, height=height, scale=scale, max_side=max_side)
    raise UnknownFormatError(fmt, names_of("chart"))


def _chart_rows(df: pl.DataFrame, units: pl.Expr, *, keep: tuple[str, ...] = ()) -> pl.DataFrame:
    """Give the frame of a values chart: the label of each row of parameters, the unit in brackets, and what is kept.

    The label is the parameter and its unit, and the dataset (and the resolution) before them, a line break between
    each, where the result has more than one.
    """
    n_resolutions = df["resolution"].n_unique()
    n_datasets = df["dataset"].n_unique()
    label = pl.concat_str(pl.col("parameter"), pl.lit(" ("), units, pl.lit(")"))
    if n_datasets > 1:
        label = pl.concat_str(pl.col("dataset"), pl.lit("\n"), label)
    if n_resolutions > 1:
        label = pl.concat_str(pl.col("resolution"), pl.lit("\n"), label)
    return df.select("station_id", label.alias("parameter"), "timestamp", "value", *keep)


#: margin around the station map, in pixels, which the zoom is fitted inside of; at the top room for the legend, which
#: the chart makes by itself and takes from the height of the map
_MAP_MARGIN = {"l": 10, "r": 10, "t": 50, "b": 10}
#: the share of the map the extent of the stations fills at most, which leaves room for their labels
_MAP_FILL = 0.85
#: the zoom of a single station or of stations next to each other: a town, not a street
_MAP_MAX_ZOOM = 10.0
#: width in pixels of the whole world at zoom 0 (the zoom counts 512 px tiles, as web maps do)
_MAP_WORLD_PIXELS = charts.MAP_WORLD_PIXELS
#: the latitude at which the Mercator projection ends
_MERCATOR_MAX_LATITUDE = 85.05


def _mercator_y(latitude: float) -> float:
    """Northing of a latitude in degrees on the Mercator map of the width 2 pi, the poles cut off where it ends."""
    return math.asinh(math.tan(math.radians(max(-_MERCATOR_MAX_LATITUDE, min(_MERCATOR_MAX_LATITUDE, latitude)))))


def _fit_map_view(
    min_lon: float, max_lon: float, min_lat: float, max_lat: float, *, width: int, height: int
) -> tuple[dict[str, float], float]:
    """Centre and zoom that show a box of longitudes and latitudes in a map of `width` x `height` pixels.

    The extent fills `_MAP_FILL` of the map in the direction that needs more room, the longitudes
    measured against the width and the latitudes, which are not evenly spaced in the Mercator
    projection of the map, against the height. The zoom is at most `_MAP_MAX_ZOOM` and at least 0,
    the whole world. A box that crosses the antimeridian is not told from one across the whole
    world.
    """
    south, north = _mercator_y(min_lat), _mercator_y(max_lat)
    center = {
        "lat": math.degrees(math.atan(math.sinh((south + north) / 2))),
        "lon": (min_lon + max_lon) / 2,
    }
    # a map of zoom z is 512 * 2 ** z pixels wide, which are 360 degrees and 2 pi in northing
    zooms = [_MAP_MAX_ZOOM]
    if max_lon > min_lon:
        zooms.append(math.log2(_MAP_FILL * width * 360 / (_MAP_WORLD_PIXELS * (max_lon - min_lon))))
    if north > south:
        zooms.append(math.log2(_MAP_FILL * height * 2 * math.pi / (_MAP_WORLD_PIXELS * (north - south))))
    return center, max(0.0, min(zooms))


def _station_rows(df: pl.DataFrame) -> list[_Station]:
    """Write a stations frame as the rows of a `stations` block, its timestamps as text.

    The one place that writes them: a listing of stations and the `stations` block of a values result, which
    reads its frame off `df_stations`, give the same row for the same station.
    """
    # polars types its rows as dicts of Any; they carry the station columns, checked by the tests
    return cast("list[_Station]", timestamps_to_string(df, ["start_timestamp", "end_timestamp"]).to_dicts())


@dataclass(frozen=True, kw_only=True, eq=False)
class StationsResult(_EqualByFields, ExportMixin):
    """Result class for stations.

    Built by a request (`all()` and the `filter_by_*` methods), and immutable: a filter gives a new
    result, and nothing assigns to one. Callers use `df` (the stations the request selected), the
    formats (`to_dict`, `to_json`, `to_geojson`, `to_csv`, ...) and `values()` / `history()`.
    `settings`, `options`, `parameters`, `start` and `end` read what the request was given.

    `_df_all`, `_stations_filter` and `_rank` say how `df` was selected from the stations of the request.
    They are the library's, private fields (GH-3128) that a caller does not read or pass: a caller reads `df`.
    """

    #: the request that made this result: what a later step reads the settings, the parameters and the
    #: window of, and what a provider reads its own arguments of
    request: TimeseriesRequest
    #: the selected stations, one row per resolution, dataset and station
    df: pl.DataFrame
    #: every station of the request, which `df` was selected from
    _df_all: pl.DataFrame
    #: how `df` was selected, which says why only some of the stations are in it
    _stations_filter: StationsFilter
    #: the number of stations a ranked selection asked for, which `values()` stops at
    _rank: int | None = None
    #: how many stations the selection found before a `rank` (or a cut of the answer) left `df` with fewer: what a
    #: stations answer reports as `counts.stations_matched`. None where nothing was cut, so that `df` is the count
    _matched: int | None = None
    #: the stations a name matched as well as the best one and left out of `df`, best first: what a warning of an empty
    #: answer names (GH-4874)
    _equal_matches: tuple[str, ...] = ()
    #: what the call that made this result said: the stations a request left out, a file the provider let go, a window
    #: it did not close. Each with a stable `code` and a `message`, as in the `warnings` of the REST API's `metadata`
    #: block, but only those of this call, also where a response had told more before; what is told while the request
    #: is built (`period-not-published`, `deprecated-parameter`) is in the response's record and block only (GH-4895).
    #: Empty for a result built by hand
    warnings: list[ResponseWarning] = field(default_factory=list, compare=False, repr=False)

    #: renders every format but Parquet, the compact one included (GH-4513)
    _FORMATS_NOT_RENDERED: ClassVar[frozenset[str]] = frozenset({"parquet"})

    @property
    def settings(self) -> Settings:
        """Get settings for the request."""
        return cast("Settings", self.request.settings)

    @property
    def options(self) -> Options:
        """Get the options of the request: how the values come back and how stations are chosen."""
        return cast("Options", self.request.options)

    @property
    def parameters(self) -> list[ParameterModel]:
        """Get parameters from the request."""
        return cast("list[ParameterModel]", self.request.parameters)

    @_factory_method
    def values(self) -> TimeseriesValues:
        """Build the reader of the values of these stations: `values().all()` or `values().query()`.

        A new one on every call, so that two readers never share the state of a walk over the stations.
        """
        return self.request._values._from_stations(self)  # noqa: SLF001

    @_factory_method
    def history(self) -> TimeseriesHistory:
        """Build the reader of the history of these stations: `history().query()`.

        A new one on every call.

        Raises:
            NotImplementedError: when the provider has no station history.

        """
        # If the request implementation does not provide a history implementation
        # we raise a NotImplementedError so callers can handle it explicitly.
        history = self.request._history  # noqa: SLF001
        if history is None:
            cls_name = self.request.__class__.__name__
            msg = "History not implemented for " + cls_name
            raise NotImplementedError(msg)
        return history._from_stations(self)  # noqa: SLF001

    @property
    def start(self) -> datetime | None:
        """Get the start of the requested window."""
        return cast("datetime | None", self.request.start)

    @property
    def end(self) -> datetime | None:
        """Get the end of the requested window."""
        return cast("datetime | None", self.request.end)

    @property
    def station_id(self) -> pl.Series:
        """Get station IDs from the DataFrame."""
        return self.df.get_column("station_id")

    def to_dict(self, *, with_metadata: bool = False) -> _StationsDict:
        """Format station information as dictionary.

        Args:
            with_metadata: bool whether to include metadata

        Returns:
            Dictionary with station information.

        """
        stations = _station_rows(self.df)
        if with_metadata:
            return {"metadata": _result_block(self), "stations": stations}
        return {"stations": stations}

    def to_json(self, *, with_metadata: bool = False, indent: int | bool | None = 4) -> str:
        """Format station information as JSON.

        Args:
            with_metadata: bool whether to include metadata
            indent: int or bool whether to indent the JSON

        Returns:
            JSON string with station information.

        """
        return dumps_json(self.to_dict(with_metadata=with_metadata), indent=json_indent(indent))

    def to_compact(self, *, with_metadata: bool = False) -> str:
        """Write the stations as compact text: a header and a table with a row for each station of a dataset (GH-4513).

        The header says the provider, the licence, the credit line, what wetterdienst did to the data, how the stations
        were selected and how many the selection matched, and the warnings. The table has every field of the rows of
        `to_dict()["stations"]`: a column that is null in every row is left out, and one that has the same value in
        every row of two or more is an attribute under the heading (`resolution` and `dataset`, often); the grammar
        is in `docs/usage/compact.md`. Warnings are those recorded since the request began, as for `to_json`.

        Args:
            with_metadata: Add the parameters with what they are relative to, as a table.

        Returns:
            The text, UTF-8, ending with a line `# end rows=N`

        Raises:
            ExportRefusedError: The result has no provider to describe (a bare result of a frame).

        """
        from wetterdienst.exceptions import ExportRefusedError  # noqa: PLC0415
        from wetterdienst.io.file_metadata import metadata_block  # noqa: PLC0415
        from wetterdienst.ui.render import compact_stations  # noqa: PLC0415

        block = metadata_block(self, heavy=with_metadata)
        if block is None:
            msg = (
                f"{type(self).__name__} has no provider to describe, which the compact format carries in its header; "
                "it needs the result of a request that the registry of Wetterdienst names"
            )
            raise ExportRefusedError(msg)
        return compact_stations(self, block)

    def _ogc_extra_columns(self) -> list[str]:
        """Name the station columns a provider declares beyond the core ones, such as ECCC's climate_id.

        An OGC feature carries them in its properties. A result built from a bare frame, with no
        request behind it, has none.
        """
        from wetterdienst.model.request import TimeseriesRequest  # noqa: PLC0415

        core_columns = TimeseriesRequest._base_columns  # noqa: SLF001
        return [
            column
            for column in getattr(self.request, "_base_columns", core_columns)
            if column not in core_columns and column in self.df.columns
        ]

    @staticmethod
    def _to_ogc_feature(station: dict, extra_columns: list[str]) -> _StationsOgcFeature:
        """Format one station row, with its dates already ISO strings, as an OGC feature."""
        # A position is "longitude, latitude [, elevation]" in WGS84 decimal degrees, and per
        # RFC 7946 3.1.1 it is two or more numbers, so a station without an elevation gets no z
        # rather than a null one, which strict parsers reject. A station without a latitude or
        # longitude, such as a postcode of DWD derived's climate_correction_factor, has no position
        # at all, and RFC 7946 3.2 writes such an unlocated feature with a null geometry.
        geometry: _OgcFeatureGeometry | None = None
        # A NaN or an infinity is no number of a position either: JSON has none, and it would be written as null
        if _is_finite(station["longitude"]) and _is_finite(station["latitude"]):
            coordinates = [station["longitude"], station["latitude"]]
            if _is_finite(station["elevation"]):
                coordinates.append(station["elevation"])
            geometry = {"type": "Point", "coordinates": coordinates}
        return {
            "type": "Feature",
            "properties": {
                "resolution": station["resolution"],
                "dataset": station["dataset"],
                "station_id": station["station_id"],
                "name": station["name"],
                "region": station["region"],
                "start_timestamp": station["start_timestamp"],
                "end_timestamp": station["end_timestamp"],
                # a frame a caller built by hand may lack them, as the core columns are filled by `all()`
                "wmo_id": station.get("wmo_id"),
                "wigos_id": station.get("wigos_id"),
                "icao_id": station.get("icao_id"),
                **{column: station[column] for column in extra_columns},
            },
            "geometry": geometry,
        }

    def to_ogc_feature_collection(self, *, with_metadata: bool = False) -> _StationsOgcFeatureCollection:
        """Format station information as OGC feature collection.

        Will be used by ``.to_geojson()``.

        Args:
            with_metadata: bool whether to include metadata (information about the provider and producer)

        Returns:
            Dictionary with station information as OGC feature collection.

        """
        extra_columns = self._ogc_extra_columns()
        features = [
            self._to_ogc_feature(station, extra_columns)
            for station in timestamps_to_string(self.df, ["start_timestamp", "end_timestamp"]).iter_rows(named=True)
        ]
        if with_metadata:
            return {"type": "FeatureCollection", "metadata": _result_block(self), "features": features}
        return {"type": "FeatureCollection", "features": features}

    def to_plot(self) -> alt.TopLevelMixin:
        """Create an Altair chart of the stations: points on the borders of the countries, a colour for each dataset.

        The stations without a position are left out of the map.

        Raises:
            NoStationPositionsError: where stations are listed and none has a position (`dwd/pollen`), so there is
                nothing to draw; a `RequestError`, which the REST API answers with a 422.

        """
        return self._map(DEFAULT_WIDTH, DEFAULT_HEIGHT)

    def _map(self, width: int, height: int) -> alt.TopLevelMixin:
        """Draw the station map for a picture of `width` x `height` pixels, which the stations are fitted to."""
        df = self.df
        if df.is_empty():
            return charts.empty_chart()
        # the stations without a position are left out of the map; with none that has one there is nothing to draw, and
        # the extent of the map cannot be fitted (GH-4206)
        df = df.filter(pl.col("latitude").is_not_null() & pl.col("longitude").is_not_null())
        if df.is_empty():
            raise NoStationPositionsError
        # in a fixed order: the stations of several datasets are joined in the order the lists came, and the one drawn
        # last is on top where they overlap
        df = df.sort("resolution", "dataset", "station_id", descending=[False, True, False]).select(
            "longitude",
            "latitude",
            pl.concat_str(pl.col("name"), pl.lit(" ("), pl.col("station_id"), pl.lit(")")).alias("name"),
            pl.concat_str(pl.col("resolution"), pl.lit("/"), pl.col("dataset")).alias("dataset"),
        )
        center, zoom = self._map_view(width, height)
        return charts.stations_chart(df, center=center, zoom=zoom, width=width, height=height)

    def _map_view(self, width: int, height: int) -> tuple[dict[str, float], float]:
        """Centre and zoom of the station map that show every station with a position in a `width` x `height` picture.

        A station that lacks a latitude or a longitude is not on the map, so it does not widen it (GH-4206).
        """
        placed = self.df.filter(pl.col("latitude").is_not_null() & pl.col("longitude").is_not_null())
        return _fit_map_view(
            cast("float", placed["longitude"].min()),
            cast("float", placed["longitude"].max()),
            cast("float", placed["latitude"].min()),
            cast("float", placed["latitude"].max()),
            width=max(1, width - _MAP_MARGIN["l"] - _MAP_MARGIN["r"]),
            height=max(1, height - _MAP_MARGIN["t"] - _MAP_MARGIN["b"]),
        )

    def _to_image(
        self,
        fmt: Literal["html", "png", "jpg", "svg", "pdf"],
        *,
        width: int | None = None,
        height: int | None = None,
        scale: float | None = None,
        max_side: int | None = None,
        max_points: int | None = None,
    ) -> bytes | str:
        """Create an image from the station map, or an html page.

        This method is used by ``.to_image()``. A picture of another size than the default is fitted again: the
        stations fill the same share of it.
        """
        chart = self._map(width or DEFAULT_WIDTH, height or DEFAULT_HEIGHT)
        return _draw_chart(
            chart, fmt, width=width, height=height, scale=scale, max_side=max_side, max_points=max_points
        )


class _ValuesItemDict(TypedDict):
    """Type definition for dictionary of values."""

    station_id: str
    resolution: str
    dataset: str
    parameter: str
    timestamp: Timestamp
    value: float | None
    quality_flags: str | None


class _ValuesOgcItemDict(TypedDict):
    """Type definition for a value of a GeoJSON feature: the feature's properties carry its station."""

    resolution: str
    dataset: str
    parameter: str
    timestamp: Timestamp
    value: float | None
    quality_flags: str | None


# The columns of a wide row beyond the declared ones are numbers, except the quality flags, which are
# strings. A TypedDict's `extra_items` has one type for all of them, so the schema is told apart
# here: `additionalProperties` stays numeric, which is what keeps a long row, whose `parameter` is a
# string, from passing for a wide one (GH-2282), and the flag columns are named by pattern.
def _wide_row_schema(schema: dict[str, typing.Any]) -> None:
    schema["additionalProperties"] = {"anyOf": [{"type": "number"}, {"type": "null"}]}
    schema["patternProperties"] = {"_quality_flags$": {"anyOf": [{"type": "string"}, {"type": "null"}]}}


# A wide row holds one value and one quality flags column per parameter, named after it,
# so those keys differ per request and are typed as extra items rather than declared one by one:
# a number for the value, a string for the flags. Its dataset is null in a resolution the wide
# shape merged several requested datasets into (see TimeseriesValues._widen_df).
@with_config(ConfigDict(json_schema_extra=_wide_row_schema))
class _ValuesWideItemDict(TypedDict, extra_items=float | str | None):
    """Type definition for a wide row of values."""

    station_id: str
    resolution: str
    dataset: str | None
    timestamp: Timestamp


@with_config(ConfigDict(json_schema_extra=_wide_row_schema))
class _ValuesWideOgcItemDict(TypedDict, extra_items=float | str | None):
    """Type definition for a wide row of a GeoJSON feature: the feature's properties carry its station."""

    resolution: str
    dataset: str | None
    timestamp: Timestamp


class _ValuesDictBody(TypedDict):
    """The members of `_ValuesDict` other than `metadata`."""

    stations: NotRequired[list[_Station]]
    # one item per value in the long shape, one row per timestamp in the wide one
    values: list[_ValuesItemDict] | list[_ValuesWideItemDict]


class _ValuesDict(_ValuesDictBody):
    """Type definition for dictionary of values."""

    metadata: NotRequired[_ResultMetadata]


_ValuesResultT = TypeVar("_ValuesResultT", bound="_ValuesResult[Any, Any]")


def _cut_to_stations(result: _ValuesResultT, taken: pl.Series) -> _ValuesResultT:
    """Give the estimate with only the stations of its stations list that `taken` names, as they were first chosen.

    A station is listed once for each dataset it was asked about, and stays listed under all of them while any of its
    rows is left, as the list was made of the ids of the rows and nothing else (`TimeseriesRequest.interpolate`).
    """
    stations = result.stations
    return replace(
        result,
        stations=replace(stations, df=stations.df.filter(pl.col("station_id").is_in(taken.drop_nulls().implode()))),
    )


def _undated_if_empty(result: _ValuesResultT) -> _ValuesResultT:
    """Give the result with no `data_updated_at` where it has no rows left: one of no rows is of no file."""
    return replace(result, data_updated_at=None) if result.df.is_empty() else result


# What differs between the values results is what a row and the whole dictionary look like: an
# interpolated row has `distance_mean`, a summarized one `distance`. The result is generic over those
# two, so `to_dict()` is declared as what each returns without redeclaring the method in the subclass.
_RowsT = TypeVar("_RowsT")
_DictT = TypeVar("_DictT", bound="Mapping[str, object]")


@dataclass(frozen=True, kw_only=True, eq=False)
class _ValuesResult(_EqualByFields, ExportMixin, Generic[_RowsT, _DictT]):
    """What the results of values, interpolation and summary have in common.

    A frozen result of a frame of values (`df`) and the stations it describes (`stations`), which has
    `df_stations` (the stations behind the values), the formats and the plots. Where a method is not
    a format, it gives a new result back: `filtered_by_date` and `filtered_by_sql`.
    """

    stations: StationsResult
    df: pl.DataFrame
    #: when the source says the data these values are made from was last updated: the newest such date over
    #: what was read, UTC. Null where the source states none; never the time the answer was made, which is
    #: `retrieved_at` of the answer's `metadata` block, and null for a result with no rows left (GH-2567)
    data_updated_at: datetime | None = None
    #: what the call that made this result said, those of its stations first, as `StationsResult.warnings` (GH-4895).
    #: Empty for a result built by hand
    warnings: list[ResponseWarning] = field(default_factory=list, compare=False, repr=False)
    #: whether the values are calculated by wetterdienst from readings (interpolation, summary) and not read: the
    #: `processing_note` of the answer's `metadata` block then says so (GH-2567)
    _derived: ClassVar[bool] = False

    @property
    def df_stations(self) -> pl.DataFrame:
        """Get the stations the values come from, one row per resolution, dataset and station.

        Only the stations, and the datasets of them, that have rows: a request for the stations nearest a point
        lists every station with a position, and the walk stops at the ones with data; a station that returned
        rows of one dataset and none of another has the row of the first only. Read off the values, so that a
        `ValuesResult` cut down by `filtered_by_date` or `filtered_by_sql` names the stations that are left. A row
        of nulls is a row. An interpolated or summarized result names the stations it was made from.

        A series is matched to the rows of the stations frame by resolution, dataset and station, compared as
        text. A station of the stations frame with a row is always listed, by at least one of its rows:

        - a wide row of a resolution that merged several datasets has no dataset (`TimeseriesValues._widen_df`)
          and stands for each dataset row of that resolution and station;
        - a series that the stations frame does not hold for its station (a dataset it is not listed for, which
          the collection does not produce, as it reads the datasets off that frame) stands for every row of the
          station;
        - a frame without the three key columns is matched on the station alone.
        """
        stations = self.stations.df
        if "station_id" not in self.df.columns:
            return stations.clear()
        keys = ["resolution", "dataset", "station_id"]
        if not (set(keys) <= set(self.df.columns) and set(keys) <= set(stations.columns)):
            return stations.filter(
                pl.col("station_id").cast(pl.String).is_in(self.df.get_column("station_id").cast(pl.String).implode())
            )
        # compared as text, whatever the frames hold the keys as (a null column, a categorical, an enum)
        text = [pl.col(key).cast(pl.String) for key in keys]
        held = stations.select(text).with_row_index("row")
        series = self.df.select(text).unique()
        unmatched = series.join(held.drop("row"), on=keys, how="anti")
        merged = unmatched.filter(pl.col("dataset").is_null() & pl.col("resolution").is_not_null())
        unplaced = unmatched.join(merged, on=keys, how="anti", nulls_equal=True)
        rows = pl.concat(
            [
                held.join(series, on=keys, how="semi"),
                held.join(merged.select("resolution", "station_id"), on=["resolution", "station_id"], how="semi"),
                held.join(unplaced.select("station_id"), on="station_id", how="semi"),
            ]
        ).get_column("row")
        return stations.filter(pl.int_range(pl.len()).is_in(rows.implode()))

    @staticmethod
    def _to_dict(df: pl.DataFrame) -> _RowsT:
        """Format values as dictionary.

        This method is used both by ``to_dict()``,
        and ``to_ogc_feature_collection()``, however, the latter one splits
        the DataFrame by resolution, dataset and station and calls this method for each part.
        """
        # polars types its rows as dicts of Any; they carry the columns of the item, checked by the tests
        return cast("_RowsT", timestamps_to_string(df, ["timestamp"]).to_dicts())

    def to_dict(self, *, with_metadata: bool = False, with_stations: bool = False) -> _DictT:
        """Format values as dictionary.

        Args:
            with_metadata: whether to include the `metadata` block
            with_stations: whether to include the `stations` block: `df_stations`, the stations that have a row
                in this result, one row per resolution, dataset and station. A station of the request that
                returned nothing, or whose rows `filtered_by_date` or `filtered_by_sql` cut away, is not in it,
                and the block is an empty list where no row is left. The stations of the request are `stations.df`.

        Returns:
            Dictionary with the optional `metadata` and `stations` blocks and the `values`.

        """
        # assembled key by key, as the keys come in this order and two of them are optional
        data: dict[str, object] = {}
        if with_metadata:
            data["metadata"] = _result_block(self)
        if with_stations:
            data["stations"] = _station_rows(self.df_stations)
        data["values"] = self._to_dict(self.df)
        return cast("_DictT", data)

    def to_json(
        self,
        *,
        with_metadata: bool = False,
        with_stations: bool = False,
        indent: int | bool | None = 4,
    ) -> str:
        """Format values as JSON."""
        return dumps_json(
            self.to_dict(with_metadata=with_metadata, with_stations=with_stations), indent=json_indent(indent)
        )

    def _unit_symbols(self) -> dict[str, str]:
        """Map every parameter a frame can carry to the symbol its values are written in.

        Keyed the way `_unit_symbol_key` reads a frame, by resolution and dataset as well as name.
        A canonical name is only unique within its dataset -- `sunshine_duration` is published by
        DWD in hours at 10 minutes and in minutes at an hour -- so keying on the name alone let one
        of them label the other, which is the mislabel this method exists to prevent.

        Two things the plots used to get wrong. The frame carries `name_original` unless
        `humanize` is on, while the mapping was keyed on the canonical name alone, so nothing
        matched and the label read `tmk (tmk)` -- the name where the unit belongs. And the symbol
        was always the target unit's, though `convert_units=False` leaves the values in the unit
        the source published them in: `10_minutes/solar/sunshine_duration` came back in hours under
        a label saying seconds.
        """
        convert_units = self.stations.options.convert_units
        unit_converter = UnitConverter()
        unit_converter.update_targets(self.stations.options.unit_targets)
        symbols = {}
        for parameter in self.stations.parameters:
            unit = (
                unit_converter.targets[parameter.unit_type]
                if convert_units
                else unit_converter.get_unit(parameter.unit, parameter.unit_type)
            )
            resolution = parameter.dataset.resolution.name
            dataset = parameter.dataset.name
            # either naming, since which one the frame carries depends on `humanize`
            symbols[f"{resolution}/{dataset}/{parameter.name}"] = unit.symbol
            symbols[f"{resolution}/{dataset}/{parameter.name_original}"] = unit.symbol
        return symbols

    @staticmethod
    def _unit_symbol_key() -> pl.Expr:
        """Read the key of `_unit_symbols` off a frame."""
        return pl.concat_str(pl.col("resolution"), pl.lit("/"), pl.col("dataset"), pl.lit("/"), pl.col("parameter"))

    def filtered_by_date(self, date: str) -> Self:
        """Filter values by date or date interval and return a new result of them.

        This result is left as it is.

        The date is read as the span it names, so ``"2020-05-01"`` keeps that whole day -- all 24
        readings of it for hourly data -- ``"2020-05"`` the month and ``"2020"`` the year. It is
        read in UTC, also on a result that was read with a `timezone`. An
        interval such as ``"2017-01/2019-12"`` runs from the start of the first span to the end of
        the second, and a date carrying a time (``"2020-05-01T12"``) names one instant and is
        matched exactly. See :func:`wetterdienst.model.util.filter_by_date`.
        """
        return _undated_if_empty(replace(self, df=filter_by_date(self.df, date=date))._with_stations_of_rows())  # noqa: SLF001

    def filtered_by_sql(self, sql: str) -> Self:
        """Filter the frame with the WHERE clause of an SQL query and return a new result of it.

        This result is left as it is. The date the source states for the data is kept, and is none where no row is
        left: a result of no rows is of no file.
        """
        return _undated_if_empty(super().filtered_by_sql(sql)._with_stations_of_rows())  # noqa: SLF001

    def _with_stations_of_rows(self) -> Self:
        """Give the result with the stations of the rows it holds: this one, which lists them from its values already.

        An interpolated or a summarized result lists the stations its rows were made from, so a result cut down to
        some of them lists only the stations of what is left.
        """
        return self


class _ValuesOgcFeature(TypedDict):
    """Type definition for OGC feature of values."""

    type: Literal["Feature"]
    properties: _OgcFeatureProperties
    # null for a station without a position: RFC 7946 3.2 writes an unlocated feature that way
    geometry: _OgcFeatureGeometry | None
    values: list[_ValuesOgcItemDict] | list[_ValuesWideOgcItemDict]


class _ValuesOgcFeatureCollectionBody(TypedDict):
    """The members of `_ValuesOgcFeatureCollection` but `metadata` (RFC 7946)."""

    type: Literal["FeatureCollection"]
    features: list[_ValuesOgcFeature]


class _ValuesOgcFeatureCollection(_ValuesOgcFeatureCollectionBody):
    """Type definition for OGC feature collection of values."""

    metadata: NotRequired[_ResultMetadata]


@dataclass(frozen=True, kw_only=True, eq=False)
class ValuesResult(_ValuesResult[list[_ValuesItemDict] | list[_ValuesWideItemDict], _ValuesDict]):
    """Result class for values.

    `search` is what the options `filter`, `sort`, `first` and `by` looked at, per station and series, where the
    values were read with them or `selected_rows` chose the rows; None where no row option was given. `timezone` is the
    `timezone` they were read or chosen with, which the `metadata` block of the answer names; None without one.
    """

    stations: StationsResult
    df: pl.DataFrame
    search: Searched | None = None
    timezone: str | None = None

    #: renders every format, the compact one included (GH-4445)
    _FORMATS_NOT_RENDERED: ClassVar[frozenset[str]] = frozenset()

    @records_warnings(lambda result: result.warnings)
    def selected_rows(
        self,
        *,
        filter: str | None = None,  # noqa: A002
        sort: str | None = None,
        first: int | str | None = None,
        by: str | None = None,
        max_rows: int | str | None = None,
        timezone: str | None = None,
    ) -> Self:
        """Choose the rows of this result as `filter`, `sort`, `first` and `by` say, and return a new result of them.

        The same choice as `stations.values().all(filter=..., ...)` makes, over the rows this result holds, by the same
        function (`RowSelection`), so the two give the same rows; asked of the reader it is done station by station
        as the values arrive and holds only the rows chosen, asked of the result the rows are held already. This
        result is left as it is. `search` of the new result counts what this one holds: the values it was read with,
        if it was read with options, are counted as that read did. `timezone` is the time zone by whose clock `year`,
        `month`, `day` and `hour` are read, for sub-daily values.

        Raises:
            RowSelectionError: an option whose text cannot be read.
            RowSelectionRefusedError: `value` in the wide shape, in a condition over parameters of different units,
                or beside a parameter's name; names with parameters of several resolutions.

        """
        from wetterdienst.api import Wetterdienst  # noqa: PLC0415
        from wetterdienst.model.extreme_flags import warn_flagged_rows  # noqa: PLC0415
        from wetterdienst.model.option_grammar import _read_timezone  # noqa: PLC0415
        from wetterdienst.model.row_selection import (  # noqa: PLC0415
            ParameterNames,
            RowSelectionRefusedError,
            Searched,
            parse_row_selection,
            refuse_zone_for,
            searched_of,
            station_names,
        )

        options = self.stations.options
        converter = UnitConverter()
        converter.update_targets(options.unit_targets)

        def symbol(parameter: ParameterModel) -> str:
            if options.convert_units:
                return converter.targets[parameter.unit_type].symbol
            return converter.get_unit(parameter.unit, parameter.unit_type).symbol

        names = ParameterNames.of(self.stations.parameters, humanize=options.humanize)
        selection = parse_row_selection(
            filter=filter, sort=sort, first=first, by=by, max_rows=max_rows, timezone=timezone, parameters=names
        )
        refuse_zone_for(timezone, self.stations.parameters)
        if selection is None:
            return replace(self, timezone=_read_timezone(timezone)) if timezone else self
        if "parameter" not in self.df.columns:
            selection.refuse_wide()
        if self.df.is_empty() and "station_id" not in self.df.columns:
            msg = "This result holds no values to choose rows from."
            raise RowSelectionRefusedError(msg)
        selection.refuse_for(self.stations.parameters, symbol)
        matching = selection.matching(self.df)
        df = selection.cap(matching)
        window = (self.stations.start, self.stations.end)
        # what is searched is what this result holds, long or wide, whatever read it: a result that was cut already
        # has no more values than the ones it holds
        searched = searched_of(
            self.df,
            window,
            names=station_names(self.stations.df),
            forecast=self.stations.request.metadata.kind == "forecast",
        )
        report = Searched(series=searched, selection=selection, window=window)
        report = report.with_matched(matching).with_returned(df)
        report.warn_if_capped()
        warn_flagged_rows(df, selection, Wetterdienst._network_of(type(self.stations.request)))  # noqa: SLF001
        return replace(self, df=df, search=report, timezone=_read_timezone(timezone))

    @records_warnings(lambda result: result.warnings)
    def statistics(
        self,
        aggregate: str | Sequence[str],
        *,
        by: str | Sequence[str] | None = None,
        filter: str | None = None,  # noqa: A002
        year_start: int | str | None = None,
        max_missing: int | str | None = None,
        max_missing_run: int | str | None = None,
        window: str | None = None,
        timezone: str | None = None,
        having: str | None = None,
        sort: str | None = None,
        first: int | str | None = None,
        per: str | None = None,
        max_rows: int | str | None = None,
        reference: str | None = None,
        normals: bool = False,
        trend: bool = False,
    ) -> StatisticsResult:
        """Count, average, add up or take the extremes of the values this result holds per year, month, day or hour.

        The same function as `stations.values().statistics(...)` makes (`model/group_statistics.py`, which has the
        options and the rules), over the rows this result holds, station by station: asked of the reader it is done as
        the values arrive and only the groups are held, asked of the result the rows are held already. This result is
        left as it is. The rows must be in the long shape. With `reference` the result must hold the reference years
        as well, which one read with no window does; the reader reads them itself. The normals are made of the rows
        held, a result cut with `filtered_by_date` or `filtered_by_sql` too.

        Raises:
            RowSelectionError: an option whose text cannot be read.
            RowSelectionRefusedError: an option that cannot be applied to a series of this result, or rows in the wide
                shape.

        """
        from wetterdienst.model.group_statistics import parse_statistics, statistics_of_frame  # noqa: PLC0415
        from wetterdienst.model.row_selection import RowSelectionRefusedError  # noqa: PLC0415

        plan = parse_statistics(
            aggregate,
            by=by,
            filter=filter,
            year_start=year_start,
            max_missing=max_missing,
            max_missing_run=max_missing_run,
            window=window,
            timezone=timezone,
            having=having,
            sort=sort,
            first=first,
            per=per,
            max_rows=max_rows,
            reference=reference,
            normals=normals,
            trend=trend,
        )
        if "parameter" not in self.df.columns:
            msg = (
                "`statistics` needs the long shape, where a row is one value of one parameter; this result is wide. "
                "Read the values with shape=long."
            )
            raise RowSelectionRefusedError(msg)
        options = self.stations.options
        converter = UnitConverter()
        converter.update_targets(options.unit_targets)

        def unit_of(parameter: ParameterModel) -> Unit:
            if options.convert_units:
                return converter.targets[parameter.unit_type]
            return converter.get_unit(parameter.unit, parameter.unit_type)

        return statistics_of_frame(self.stations, self.df, plan, unit_of=unit_of)

    def filtered_by_date(self, date: str) -> Self:
        """Filter values by date or date interval as `_ValuesResult.filtered_by_date` does, without the report.

        The rows left are not those `search` counted, so the new result has none.
        """
        return replace(super().filtered_by_date(date), search=None)

    def filtered_by_sql(self, sql: str) -> Self:
        """Filter the frame with a WHERE clause as `_ValuesResult.filtered_by_sql` does, without the report.

        The rows left are not those `search` counted, so the new result has none.
        """
        return replace(super().filtered_by_sql(sql), search=None)

    def _long_frame(self) -> pl.DataFrame:
        """Give the values in the long shape, whatever shape the frame is in: a wide one is turned back, flags kept."""
        if "parameter" in self.df.columns or self.df.is_empty():
            return self.df
        return self._lengthen(self.df, with_flags=True)

    def to_parquet(self, *, with_metadata: bool = False) -> bytes:
        """Write the rows as a Parquet file, with the licence, the credit line and the date in its key-value metadata.

        What `to_target` writes for a `.parquet` file. The keys are `attribution`, `license`, `license_url`,
        `provider`, `processing_note`, `retrieved_at`, `data_updated_at` (each where there is one) and
        `wetterdienst_metadata`, the whole `metadata` block of the REST API as JSON.

        Args:
            with_metadata: Add to the block the unit of every parameter and what `quality_flags` holds.

        Returns:
            The bytes of the file

        Raises:
            ExportRefusedError: `with_metadata` for a request that the `Wetterdienst` registry does not name, which has
                no provider to describe. Without it, such a file is written with no metadata.

        """
        from wetterdienst.io.file_metadata import metadata_block, parquet_bytes, require_block  # noqa: PLC0415

        if with_metadata:
            block = require_block(self, heavy=True, beside="the Parquet file")
        else:
            block = metadata_block(self, heavy=False)
        return parquet_bytes(self.df, block)

    def to_compact(self, *, with_metadata: bool = False) -> str:
        """Write the values as compact text: a header, the stations and a table of values for each series (GH-4445).

        The text carries the provider, the licence, the credit line, what wetterdienst did to the data and the
        warnings of the answer in its header, the unit of every parameter in its column line and the quality flags as
        the default of a column and the periods that differ; the grammar is in `docs/usage/compact.md`. Warnings are
        those recorded since the request began, as for `to_json`.

        Args:
            with_metadata: Add the settings the values were read with, the parameters with what they are relative to
                and what the quality flags hold, as tables.

        Returns:
            The text, UTF-8, ending with a line `# end rows=N`

        Raises:
            ExportRefusedError: The result has no provider to describe (a bare result of a frame).

        """
        from wetterdienst.exceptions import ExportRefusedError  # noqa: PLC0415
        from wetterdienst.io.file_metadata import metadata_block  # noqa: PLC0415
        from wetterdienst.ui.render import ValuesSettings, _applied_settings, compact_values  # noqa: PLC0415

        block = metadata_block(self, heavy=with_metadata)
        if block is None:
            msg = (
                f"{type(self).__name__} has no provider to describe, which the compact format carries in its header; "
                "it needs the result of a values request that the registry of Wetterdienst names"
            )
            raise ExportRefusedError(msg)
        settings = _applied_settings(ValuesSettings, self.stations.options) if with_metadata else None
        return compact_values(self, block, settings=settings)

    def to_ogc_feature_collection(self, *, with_metadata: bool = False) -> _ValuesOgcFeatureCollection:
        """Format values as OGC feature collection."""
        # The stations frame holds one row per resolution, dataset and station, so a feature is one
        # dataset of one station and carries that dataset's values only, save in a resolution the
        # wide shape merged several datasets into, which is one feature per station (see below).
        values_by_series = {
            key: df.drop("station_id")
            for key, df in self.df.partition_by(
                ["resolution", "dataset", "station_id"], as_dict=True, maintain_order=True
            ).items()
        }
        # cut down to the stations that returned values before walking the rows: a ranked request
        # keeps every station with a position in the stations frame (see TimeseriesRequest.filter_by_rank)
        df_stations = self.stations.df.join(
            self.df.select("resolution", "station_id").unique(),
            on=["resolution", "station_id"],
            how="semi",
        )
        # The wide shape names no dataset on a row of a resolution it merged several requested
        # datasets into (see TimeseriesValues._widen_df), as such a row holds the columns of each.
        # A station there gets one feature with a null dataset, which spans the merged datasets'
        # dates: the earliest start and the latest end.
        merged_resolutions = {resolution for resolution, dataset, _ in values_by_series if dataset is None}
        if merged_resolutions:
            merged = pl.col("resolution").is_in(merged_resolutions)
            station_key = ["resolution", "station_id"]
            df_stations = df_stations.with_columns(
                pl.when(merged).then(None).otherwise(pl.col("dataset")).alias("dataset"),
                pl.when(merged)
                .then(pl.col("start_timestamp").min().over(station_key))
                .otherwise(pl.col("start_timestamp"))
                .alias("start_timestamp"),
                pl.when(merged)
                .then(pl.col("end_timestamp").max().over(station_key))
                .otherwise(pl.col("end_timestamp"))
                .alias("end_timestamp"),
            ).unique(subset=["resolution", "dataset", "station_id"], keep="first", maintain_order=True)
        extra_columns = self.stations._ogc_extra_columns()  # noqa: SLF001
        features: list[_ValuesOgcFeature] = []
        for station in timestamps_to_string(df_stations, ["start_timestamp", "end_timestamp"]).iter_rows(named=True):
            df_values = values_by_series.get((station["resolution"], station["dataset"], station["station_id"]))
            if df_values is None:
                continue
            feature = self.stations._to_ogc_feature(station, extra_columns)  # noqa: SLF001
            # the frame lost its station_id above, so a row is the feature's own kind
            values = cast("list[_ValuesOgcItemDict] | list[_ValuesWideOgcItemDict]", self._to_dict(df_values))
            features.append(
                {
                    "type": feature["type"],
                    "properties": feature["properties"],
                    "geometry": feature["geometry"],
                    "values": values,
                }
            )
        if with_metadata:
            return {
                "type": "FeatureCollection",
                "metadata": _result_block(self),
                "features": features,
            }
        return {"type": "FeatureCollection", "features": features}

    def to_plot(self) -> alt.TopLevelMixin:
        """Create an Altair chart of the values: lines and markers, a row for each parameter, a colour for a station."""
        df = self.df
        if "parameter" not in df.columns:
            df = self._lengthen(df)
        if df.is_empty():
            return charts.empty_chart()
        rows = _chart_rows(df, self._unit_symbol_key().replace(self._unit_symbols()))
        return charts.values_chart(rows)

    def _lengthen(self, df: pl.DataFrame, *, with_flags: bool = False) -> pl.DataFrame:
        """Turn a wide values frame back into the long one `to_plot` draws.

        Undoes what `TimeseriesValues._widen_df` did. A column is named after its dataset as well
        whenever the request spans more than one dataset, and that name is how the dataset is told
        on a row of a resolution the wide shape merged several datasets into, which names none.

        A null is left out, as the long shape leaves it out by default: the wide shape writes one
        wherever a column has no reading at a row another column has one at, and a column of one
        resolution is null throughout the rows of another, as the widening joins on the resolution.
        Kept, those would draw a series under a resolution it does not belong to. The quality
        flags columns are not drawn.

        The rows are put in the order a long result holds them in, which is the order the plot
        lays its facets out and colours its stations in: station by station, as they were
        collected, and sorted within each station by resolution, dataset and parameter.

        With `with_flags` the quality flags are kept, in a column `quality_flags`, and so is a reading with no value
        that has some (the wide shape keeps what the source wrote in its place): the long shape of the answer, which
        the compact format is written from.
        """
        datasets_by_resolution: dict[str, set[str]] = {}
        for parameter in self.stations.parameters:
            datasets_by_resolution.setdefault(parameter.dataset.resolution.name, set()).add(parameter.dataset.name)
        prefixed = len(set().union(*datasets_by_resolution.values())) > 1
        keys = ("station_id", "resolution", "dataset", "timestamp")
        columns = [
            column
            for column in df.columns
            if column not in keys
            and not (column.endswith("_quality_flags") and column.removesuffix("_quality_flags") in df.columns)
        ]
        series = []
        for (resolution,), df_resolution in df.group_by("resolution", maintain_order=True):
            for column in columns:
                dataset = pl.col("dataset")
                parameter = column
                if prefixed:
                    matches = [
                        name
                        for name in datasets_by_resolution.get(str(resolution), ())
                        if column.startswith(f"{name}_")
                    ]
                    if not matches:
                        continue
                    # the longest, should one dataset's name begin with another's
                    name = max(matches, key=len)
                    dataset = pl.lit(name)
                    parameter = column.removeprefix(f"{name}_")
                flags = f"{column}_quality_flags"
                present = pl.col(column).is_not_null()
                selected = [
                    pl.col("station_id"),
                    pl.col("resolution"),
                    dataset.alias("dataset"),
                    pl.lit(parameter).alias("parameter"),
                    pl.col("timestamp"),
                    pl.col(column).cast(pl.Float64).alias("value"),
                ]
                if with_flags:
                    flagged = pl.col(flags) if flags in df.columns else pl.lit(None, dtype=pl.String)
                    present = present | flagged.is_not_null()
                    selected.append(flagged.alias("quality_flags"))
                series.append(df_resolution.filter(present).select(selected))
        if not series:
            return pl.DataFrame()
        # the stations in the order they come in, and stable, so that a series keeps its timestamps' order
        stations = pl.Enum(df.get_column("station_id").unique(maintain_order=True))
        return pl.concat(series).sort(
            pl.col("station_id").cast(stations), "resolution", "dataset", "parameter", maintain_order=True
        )

    def _to_image(
        self,
        fmt: Literal["html", "png", "jpg", "svg", "pdf"],
        *,
        width: int | None = None,
        height: int | None = None,
        scale: float | None = None,
        max_side: int | None = None,
        max_points: int | None = None,
    ) -> bytes | str:
        """Create an image from the values chart, or an html page.

        This method is used by ``.to_image()``.
        """
        return _draw_chart(
            self.to_plot(), fmt, width=width, height=height, scale=scale, max_side=max_side, max_points=max_points
        )


# One history as the `History` model of `model/history.py` dumps it, with its timestamps written as text
# (`_written_timestamps`). The records are the models' fields one for one, with `valid_from` and `valid_to` as `str`;
# `tests/model/test_history_dict.py` holds each to its model, so a field added there fails until it is added here.
@with_config(ConfigDict(extra="forbid"))
class _HistoryStationName(TypedDict):
    """One name of a station, for the period it held."""

    station_id: str
    station_name: str
    valid_from: Timestamp
    valid_to: Timestamp | None


@with_config(ConfigDict(extra="forbid"))
class _HistoryOperatorName(TypedDict):
    """One name of a station's operator, for the period it held."""

    station_id: str
    operator_name: str
    valid_from: Timestamp
    valid_to: Timestamp | None


@with_config(ConfigDict(extra="forbid"))
class _HistoryNames(TypedDict):
    """The names of a station and of its operator."""

    station: list[_HistoryStationName]
    operator: list[_HistoryOperatorName]


@with_config(ConfigDict(extra="forbid"))
class _HistoryParameter(TypedDict):
    """How a parameter was measured at a station, for a period."""

    station_id: str
    valid_from: Timestamp
    valid_to: Timestamp
    station_name: str
    parameter: str
    description: str | None
    unit: str | None
    data_source: str | None
    extra_info: str | None
    special: str | None
    literature: str | None


@with_config(ConfigDict(extra="forbid"))
class _HistoryDevice(TypedDict):
    """A device of a station, for the period it was in use."""

    device_type: str | None
    station_id: str
    station_name: str | None
    longitude: float | None
    latitude: float | None
    station_elevation: float | None
    device_height: float | None
    valid_from: Timestamp
    valid_to: Timestamp
    method: str | None


@with_config(ConfigDict(extra="forbid"))
class _HistoryGeography(TypedDict):
    """Where a station was, for a period."""

    station_id: str
    station_elevation: float | None
    latitude: float | None
    longitude: float | None
    valid_from: Timestamp
    valid_to: Timestamp | None
    station_name: str | None


@with_config(ConfigDict(extra="forbid"))
class _HistoryMissing(TypedDict):
    """A summary of the missing data of a parameter, or one period of it: the two have the same fields."""

    station_id: str
    station_name: str | None
    parameter: str
    valid_from: Timestamp
    valid_to: Timestamp
    missing_count: int | None
    description: str | None


@with_config(ConfigDict(extra="forbid"))
class _HistoryMissingData(TypedDict):
    """The summaries of a station's missing data, and the periods it is missing for."""

    summary: list[_HistoryMissing]
    periods: list[_HistoryMissing]


@with_config(ConfigDict(extra="forbid"))
class _HistoryEntry(TypedDict):
    """The history of one station and dataset: who it is of, and the sections asked for (all where none were)."""

    station_id: str
    # null for a provider whose history covers the station as a whole
    resolution: str | None
    dataset: str | None
    name: NotRequired[_HistoryNames]
    parameter: NotRequired[list[_HistoryParameter]]
    device: NotRequired[list[_HistoryDevice]]
    geography: NotRequired[list[_HistoryGeography]]
    missing_data: NotRequired[_HistoryMissingData]


class _HistoryDict(TypedDict):
    """Type definition for the dictionary of station histories."""

    metadata: NotRequired[_ResultMetadata]
    stations: NotRequired[list[_Station]]
    # one history per station and dataset, each as the `History` model dumps it, its timestamps as text
    histories: list[_HistoryEntry]


# `station_id`, `resolution` and `dataset` say which station and dataset a history belongs to; they are
# not sections of it and are always kept
_HISTORY_IDENTIFIERS = frozenset({"station_id", "resolution", "dataset"})


def select_history_sections(
    history: Mapping[str, typing.Any], sections: AbstractSet[str] | None
) -> dict[str, typing.Any]:
    """Keep the requested sections of a dumped station history, all of them when none are requested.

    In the history's own field order rather than the order of `sections`, which is a set, so the
    same request always answers the same document. `station_id`, `resolution` and `dataset` say
    which station and dataset the history belongs to, are not sections and are always kept.
    """
    if not sections:
        return dict(history)
    return {key: value for key, value in history.items() if key in _HISTORY_IDENTIFIERS or key in sections}


def _written_timestamps(value: typing.Any) -> typing.Any:  # noqa: ANN401
    """Give a dumped history with its datetimes written in the one format of the library."""
    if isinstance(value, datetime):
        return format_timestamp(value)
    if isinstance(value, dict):
        return {key: _written_timestamps(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_written_timestamps(item) for item in value]
    return value


def history_to_dict(
    stations: StationsResult,
    histories: Iterable[History],
    *,
    with_metadata: bool = False,
    with_stations: bool = False,
    sections: AbstractSet[str] | None = None,
    warnings: Sequence[ResponseWarning] | None = None,
) -> _HistoryDict:
    """Format station histories as one dictionary, which is the body REST and the CLI answer with.

    The `metadata` block of `with_metadata` is the REST API's (GH-4895), made once the histories are read, as its
    `counts` give how many there are; `warnings` are those of the result it is made for, `stations` ones where none.
    """
    histories_written = [
        select_history_sections(_written_timestamps(history.model_dump(mode="python")), sections)
        for history in histories
    ]
    # assembled key by key, as the keys come in this order and two of them are optional
    data: dict[str, object] = {}
    if with_metadata:
        data["metadata"] = _history_block(stations, rows=len(histories_written), warnings=warnings)
    if with_stations:
        data["stations"] = stations.to_dict(with_metadata=False)["stations"]
    data["histories"] = histories_written
    return cast("_HistoryDict", data)


def _history_block(
    stations: StationsResult, *, rows: int, warnings: Sequence[ResponseWarning] | None = None
) -> _ResultMetadata:
    """Give the `metadata` block of a history: that of its stations, counting its histories as the rows."""
    from wetterdienst.api import Wetterdienst  # noqa: PLC0415
    from wetterdienst.ui.response_metadata import metadata_to_dict, result_metadata  # noqa: PLC0415

    provider, _, network = Wetterdienst._network_of(type(stations.request)).partition("/")  # noqa: SLF001
    if not network:
        msg = (
            "A history has no provider to describe, so it has no `metadata` block; with_metadata needs the result of "
            "a request that the registry of Wetterdienst names"
        )
        raise ExportRefusedError(msg)
    block = result_metadata(
        stations,
        provider=provider,
        network=network,
        heavy=True,
        rows=rows,
        warnings=warnings_of(stations.warnings if warnings is None else warnings),
    )
    return cast("_ResultMetadata", metadata_to_dict(block))


def history_to_json(
    stations: StationsResult,
    histories: Iterable[History],
    *,
    with_metadata: bool = False,
    with_stations: bool = False,
    sections: AbstractSet[str] | None = None,
    indent: int | bool | None = 4,
    warnings: Sequence[ResponseWarning] | None = None,
) -> str:
    """Format station histories as JSON, as `history_to_dict` has them."""
    data = history_to_dict(
        stations,
        histories,
        with_metadata=with_metadata,
        with_stations=with_stations,
        sections=sections,
        warnings=warnings,
    )
    return dumps_json(data, indent=json_indent(indent))


def history_to_compact(
    stations: StationsResult,
    histories: Iterable[History],
    *,
    with_metadata: bool = False,
    with_stations: bool = False,
    sections: AbstractSet[str] | None = None,
    warnings: Sequence[ResponseWarning] | None = None,
) -> str:
    """Format station histories as compact text, from the dictionary `history_to_dict` has (GH-4622).

    Raises:
        ExportRefusedError: The stations are those of a request that the registry of Wetterdienst does not name, so
            there is no provider to describe in the header.

    """
    from wetterdienst.api import Wetterdienst  # noqa: PLC0415
    from wetterdienst.ui.render import compact_history  # noqa: PLC0415
    from wetterdienst.ui.response_metadata import metadata_to_dict, result_metadata  # noqa: PLC0415

    provider, _, network = Wetterdienst._network_of(type(stations.request)).partition("/")  # noqa: SLF001
    if not network:
        msg = (
            "A history has no provider to describe, which the compact format carries in its header; "
            "it needs the result of a request that the registry of Wetterdienst names"
        )
        raise ExportRefusedError(msg)
    answer = history_to_dict(stations, histories, with_stations=with_stations, sections=sections)
    # built once the histories are read, so that the warnings of the read are in it
    block = result_metadata(
        stations,
        provider=provider,
        network=network,
        heavy=with_metadata,
        rows=len(answer["histories"]),
        warnings=warnings_of(stations.warnings if warnings is None else warnings),
    )
    return compact_history(metadata_to_dict(block), answer)


@dataclass(frozen=True, kw_only=True, eq=False)
class HistoryResult(_EqualByFields):
    """Result class for history data: how one station and dataset changed over time."""

    stations: StationsResult
    history: History
    #: what the call that made this result said, as `StationsResult.warnings` does (GH-4895)
    warnings: list[ResponseWarning] = field(default_factory=list, compare=False, repr=False)

    def to_dict(
        self,
        *,
        with_metadata: bool = False,
        with_stations: bool = False,
        sections: AbstractSet[str] | None = None,
    ) -> _HistoryDict:
        """Format the history as dictionary, with the one history under `histories`.

        Args:
            with_metadata: whether to include metadata about the provider and producer
            with_stations: whether to include the stations of the request
            sections: the sections of the history to keep (name, parameter, device, geography,
                missing_data), all of them when not given

        Returns:
            Dictionary with the history, its timestamps as text in the format of the other results.

        """
        return history_to_dict(
            self.stations,
            [self.history],
            with_metadata=with_metadata,
            with_stations=with_stations,
            sections=sections,
            warnings=self.warnings,
        )

    def to_json(
        self,
        *,
        with_metadata: bool = False,
        with_stations: bool = False,
        sections: AbstractSet[str] | None = None,
        indent: int | bool | None = 4,
    ) -> str:
        """Format the history as JSON, as `to_dict` has it."""
        return history_to_json(
            self.stations,
            [self.history],
            with_metadata=with_metadata,
            with_stations=with_stations,
            sections=sections,
            indent=indent,
            warnings=self.warnings,
        )

    def to_compact(
        self,
        *,
        with_metadata: bool = False,
        with_stations: bool = False,
        sections: AbstractSet[str] | None = None,
    ) -> str:
        """Format the history as compact text, with the one history in its tables (GH-4622).

        The header says the provider, the licence, the credit line, what wetterdienst did to the data and the
        warnings; the tables hold every field of `to_dict()`: which history it is, and a row for each record of each
        section. The grammar is in `docs/usage/compact.md`.

        Args:
            with_metadata: Add the parameters with what they are relative to, as a table.
            with_stations: Add the stations of the request as a table.
            sections: The sections of the history to keep (name, parameter, device, geography, missing_data), all of
                them when not given.

        Returns:
            The text, UTF-8, ending with a line `# end rows=N`, N the histories.

        Raises:
            ExportRefusedError: The result has no provider to describe (a request the registry does not name).

        """
        return history_to_compact(
            self.stations,
            [self.history],
            with_metadata=with_metadata,
            with_stations=with_stations,
            sections=sections,
            warnings=self.warnings,
        )

    def to_format(self, fmt: str, **kwargs: Any) -> str:  # noqa: ANN401
        """Format the history in the format asked for, which is JSON or the compact text: the two a history has.

        Like `to_format` of the other results, it takes the one set of arguments a caller builds for every format and
        gives `to_json` or `to_compact` those it takes (`with_metadata`, `with_stations`, `sections`, `indent`).

        Args:
            fmt: The format, `json` or `compact` in any case
            **kwargs: Arguments for `to_json` or `to_compact`, of which it is given those it takes

        Returns:
            The history as JSON, as `to_json` has it, or as compact text, as `to_compact` has it.

        Raises:
            UnknownFormatError: `fmt` is neither; a history is no table, so there is no CSV. It is a `KeyError` and
                a `ValueError`.
            TypeError: An argument that is the name of none of the arguments any format takes, and not `sections`.

        """
        return render_data_format(self, fmt, kwargs, only=("json", "compact"), also=("sections",))


def _estimate_to_compact(result: InterpolatedValuesResult | SummarizedValuesResult, *, with_metadata: bool) -> str:
    """Write an interpolation or a summary as compact text, as `ValuesResult.to_compact` writes values (GH-4513)."""
    from wetterdienst.exceptions import ExportRefusedError  # noqa: PLC0415
    from wetterdienst.io.file_metadata import metadata_block  # noqa: PLC0415
    from wetterdienst.ui.render import (  # noqa: PLC0415
        InterpolationSettings,
        SummarySettings,
        _applied_settings,
        compact_estimate,
    )

    block = metadata_block(result, heavy=with_metadata)
    if block is None:
        msg = (
            f"{type(result).__name__} has no provider to describe, which the compact format carries in its header; "
            "it needs the result of a request that the registry of Wetterdienst names"
        )
        raise ExportRefusedError(msg)
    applied = InterpolationSettings if isinstance(result, InterpolatedValuesResult) else SummarySettings
    settings = _applied_settings(applied, result.stations.options) if with_metadata else None
    return compact_estimate(result, block, settings=settings)


class _InterpolatedOrSummarizedOgcFeatureProperties(TypedDict):
    """Type definition for OGC feature properties of interpolated or summarized values."""

    station_id: str
    name: str


class _InterpolatedValuesItemDict(TypedDict):
    """Type definition for dictionary of interpolated values."""

    station_id: str
    resolution: str
    dataset: str
    parameter: str
    timestamp: Timestamp
    value: float | None
    distance_mean: float | None
    taken_station_ids: list[str]


class _InterpolatedValuesDictBody(TypedDict):
    """The members of `_InterpolatedValuesDict` other than `metadata`."""

    stations: NotRequired[list[_EstimateStation]]
    values: list[_InterpolatedValuesItemDict]


class _InterpolatedValuesDict(_InterpolatedValuesDictBody):
    """Type definition for dictionary of interpolated values."""

    metadata: NotRequired[_ResultMetadata]


class _InterpolatedValuesOgcFeature(TypedDict):
    """Type definition for OGC feature of interpolated values."""

    type: Literal["Feature"]
    properties: _InterpolatedOrSummarizedOgcFeatureProperties
    geometry: _OgcFeatureGeometry
    stations: list[_EstimateStation]
    values: list[_InterpolatedValuesItemDict]


class _InterpolatedValuesOgcFeatureCollectionBody(TypedDict):
    """The members of `_InterpolatedValuesOgcFeatureCollection` but `metadata` (RFC 7946)."""

    type: Literal["FeatureCollection"]
    features: list[_InterpolatedValuesOgcFeature]


class _InterpolatedValuesOgcFeatureCollection(_InterpolatedValuesOgcFeatureCollectionBody):
    """Type definition for OGC feature collection of interpolated values."""

    metadata: NotRequired[_ResultMetadata]


@dataclass(frozen=True, kw_only=True, eq=False)
class InterpolatedValuesResult(_ValuesResult[list[_InterpolatedValuesItemDict], _InterpolatedValuesDict]):
    """Result class for interpolated values."""

    _derived: ClassVar[bool] = True
    #: renders every format but Parquet, the compact one included (GH-4513)
    _FORMATS_NOT_RENDERED: ClassVar[frozenset[str]] = frozenset({"parquet"})

    stations: StationsResult
    df: pl.DataFrame
    latlon: tuple[float, float]
    elevation: float | None = None

    @property
    def df_stations(self) -> pl.DataFrame:
        """Get the stations the values were interpolated from, which `stations` is already cut down to."""
        return self.stations.df

    def _with_stations_of_rows(self) -> Self:
        """Give the result listing the stations that some row left names, after a cut of the rows."""
        if "taken_station_ids" not in self.df.columns:
            return self
        return _cut_to_stations(self, self.df.get_column("taken_station_ids").explode())

    def to_compact(self, *, with_metadata: bool = False) -> str:
        """Write the interpolated values as compact text: a header, the stations used and a table of values (GH-4513).

        The header says the point, the provider, the licence, the credit line, what wetterdienst did to the data and
        the warnings. The stations table says each station's distance from the point; the table of values has a
        row for each timestamp, a column for each parameter with its unit in the column line, and `basis`, the
        stations each reading was calculated from and their mean distance, as a default and the periods that differ.
        The grammar is in `docs/usage/compact.md`.

        Args:
            with_metadata: Add what it was made with (the distances among them), the parameters with what they are
                relative to, as header lines and tables.

        Returns:
            The text, UTF-8, ending with a line `# end rows=N`

        Raises:
            ExportRefusedError: The result has no provider to describe (a bare result of a frame).

        """
        return _estimate_to_compact(self, with_metadata=with_metadata)

    def to_ogc_feature_collection(self, *, with_metadata: bool = False) -> _InterpolatedValuesOgcFeatureCollection:
        """Format interpolated values as OGC feature collection."""
        latitude, longitude = self.latlon
        name = f"interpolation({latitude:.4f},{longitude:.4f})"
        if self.elevation is not None:
            name = f"interpolation({latitude:.4f},{longitude:.4f},{self.elevation:.1f}m)"
        feature: _InterpolatedValuesOgcFeature = {
            "type": "Feature",
            "properties": {
                # the id of the point, which is this name hashed -- read out of the frame, it took
                # a result that came back with no rows down with an out-of-bounds gather
                "station_id": create_station_id_from_string(name),
                "name": name,
            },
            "geometry": {
                # WGS84 is implied and coordinates represent decimal degrees
                # ordered as "longitude, latitude [,elevation]" with z expressed
                # as metres above mean sea level per WGS84.
                # -- http://wiki.geojson.org/RFC-001
                "type": "Point",
                # the z coordinate when there is one, which is what tells two answers for one
                # place apart: 200 m and 1500 m are different weather
                "coordinates": [longitude, latitude]
                if self.elevation is None
                else [longitude, latitude, self.elevation],
            },
            "stations": cast("list[_EstimateStation]", self.stations.to_dict(with_metadata=False)["stations"]),
            "values": self.to_dict(with_metadata=False, with_stations=False)["values"],
        }
        if with_metadata:
            return {
                "type": "FeatureCollection",
                "metadata": _result_block(self),
                "features": [feature],
            }
        return {"type": "FeatureCollection", "features": [feature]}

    def to_plot(self) -> alt.TopLevelMixin:
        """Create an Altair chart of the interpolated values: the stations taken are in the tooltip of a marker."""
        df = self.df
        if df.is_empty():
            return charts.empty_chart()
        df = df.with_columns(pl.col("taken_station_ids").list.join(",").alias("taken_station_ids"))
        rows = _chart_rows(df, self._unit_symbol_key().replace(self._unit_symbols()), keep=("taken_station_ids",))
        return charts.values_chart(rows, tooltip="taken_station_ids")

    def _to_image(
        self,
        fmt: Literal["html", "png", "jpg", "svg", "pdf"],
        *,
        width: int | None = None,
        height: int | None = None,
        scale: float | None = None,
        max_side: int | None = None,
        max_points: int | None = None,
    ) -> bytes | str:
        """Create an image from the chart of the interpolated values, or an html page.

        This method is used by ``.to_image()``.
        """
        return _draw_chart(
            self.to_plot(), fmt, width=width, height=height, scale=scale, max_side=max_side, max_points=max_points
        )


class _SummarizedValuesItemDict(TypedDict):
    """Format summarized values as dictionary."""

    station_id: str
    resolution: str
    dataset: str
    parameter: str
    timestamp: Timestamp
    value: float | None
    distance: float | None
    taken_station_id: str | None


class _SummarizedValuesDictBody(TypedDict):
    """The members of `_SummarizedValuesDict` other than `metadata`."""

    stations: NotRequired[list[_EstimateStation]]
    values: list[_SummarizedValuesItemDict]


class _SummarizedValuesDict(_SummarizedValuesDictBody):
    """Format summarized values as dictionary."""

    metadata: NotRequired[_ResultMetadata]


class _SummarizedValuesOgcFeature(TypedDict):
    """Format summarized values as OGC feature."""

    type: Literal["Feature"]
    properties: _InterpolatedOrSummarizedOgcFeatureProperties
    geometry: _OgcFeatureGeometry
    stations: list[_EstimateStation]
    values: list[_SummarizedValuesItemDict]


class _SummarizedValuesOgcFeatureCollectionBody(TypedDict):
    """The members of `_SummarizedValuesOgcFeatureCollection` but `metadata` (RFC 7946)."""

    type: Literal["FeatureCollection"]
    features: list[_SummarizedValuesOgcFeature]


class _SummarizedValuesOgcFeatureCollection(_SummarizedValuesOgcFeatureCollectionBody):
    """Format summarized values as OGC feature collection."""

    metadata: NotRequired[_ResultMetadata]


@dataclass(frozen=True, kw_only=True, eq=False)
class SummarizedValuesResult(_ValuesResult[list[_SummarizedValuesItemDict], _SummarizedValuesDict]):
    """Calculate summary of stations and parameters."""

    _derived: ClassVar[bool] = True
    #: renders every format but Parquet, the compact one included (GH-4513)
    _FORMATS_NOT_RENDERED: ClassVar[frozenset[str]] = frozenset({"parquet"})

    stations: StationsResult
    df: pl.DataFrame
    latlon: tuple[float, float]
    elevation: float | None = None

    @property
    def df_stations(self) -> pl.DataFrame:
        """Get the stations the values were summarized from, which `stations` is already cut down to."""
        return self.stations.df

    def _with_stations_of_rows(self) -> Self:
        """Give the result listing the stations that some row left names, after a cut of the rows."""
        if "taken_station_id" not in self.df.columns:
            return self
        return _cut_to_stations(self, self.df.get_column("taken_station_id"))

    def to_compact(self, *, with_metadata: bool = False) -> str:
        """Write the summarized values as compact text: a header, the stations used and a table of values (GH-4513).

        The header says the point, the provider, the licence, the credit line, what wetterdienst did to the data and
        the warnings. The stations table says each station's distance from the point; the table of values has a
        row for each timestamp, a column for each parameter with its unit in the column line, and `basis`, the
        station each reading was taken from and its distance, as a default and the periods that differ. The grammar is
        in `docs/usage/compact.md`.

        Args:
            with_metadata: Add what it was made with (the distances among them), the parameters with what they are
                relative to, as header lines and tables.

        Returns:
            The text, UTF-8, ending with a line `# end rows=N`

        Raises:
            ExportRefusedError: The result has no provider to describe (a bare result of a frame).

        """
        return _estimate_to_compact(self, with_metadata=with_metadata)

    def to_ogc_feature_collection(self, *, with_metadata: bool = False) -> _SummarizedValuesOgcFeatureCollection:
        """Export summarized values as OGC feature collection."""
        latitude, longitude = self.latlon
        name = f"summary({latitude:.4f},{longitude:.4f})"
        if self.elevation is not None:
            name = f"summary({latitude:.4f},{longitude:.4f},{self.elevation:.1f}m)"
        feature: _SummarizedValuesOgcFeature = {
            "type": "Feature",
            "properties": {
                # the id of the point, which is this name hashed -- read out of the frame, it took
                # a result that came back with no rows down with an out-of-bounds gather
                "station_id": create_station_id_from_string(name),
                "name": name,
            },
            "geometry": {
                # WGS84 is implied and coordinates represent decimal degrees
                # ordered as "longitude, latitude [,elevation]" with z expressed
                # as metres above mean sea level per WGS84.
                # -- http://wiki.geojson.org/RFC-001
                "type": "Point",
                # the z coordinate when there is one, which is what tells two answers for one
                # place apart: 200 m and 1500 m are different weather
                "coordinates": [longitude, latitude]
                if self.elevation is None
                else [longitude, latitude, self.elevation],
            },
            "stations": cast("list[_EstimateStation]", self.stations.to_dict(with_metadata=False)["stations"]),
            "values": self.to_dict(with_metadata=False, with_stations=False)["values"],
        }
        if with_metadata:
            return {
                "type": "FeatureCollection",
                "metadata": _result_block(self),
                "features": [feature],
            }
        return {"type": "FeatureCollection", "features": [feature]}

    def to_plot(self) -> alt.TopLevelMixin:
        """Create an Altair chart of the summarized values: the station taken is in the tooltip of a marker."""
        df = self.df
        if df.is_empty():
            return charts.empty_chart()
        rows = _chart_rows(df, self._unit_symbol_key().replace(self._unit_symbols()), keep=("taken_station_id",))
        return charts.values_chart(rows, tooltip="taken_station_id")

    def _to_image(
        self,
        fmt: Literal["html", "png", "jpg", "svg", "pdf"],
        *,
        width: int | None = None,
        height: int | None = None,
        scale: float | None = None,
        max_side: int | None = None,
        max_points: int | None = None,
    ) -> bytes | str:
        """Create an image from the chart of the summarized values, or an html page.

        This method is used by ``.to_image()``.
        """
        return _draw_chart(
            self.to_plot(), fmt, width=width, height=height, scale=scale, max_side=max_side, max_points=max_points
        )


@runtime_checkable
class FormattableResult(Protocol):
    """What the results have in common: their data as a dictionary, as JSON and in a format asked for by name (GH-3449).

    `StationsResult`, `ValuesResult`, `InterpolatedValuesResult`, `SummarizedValuesResult`, `HistoryResult` and the
    `DwdWeatherAlertResult` of `dwd/alerts` satisfy it without inheriting from it, so a function that writes whatever
    a request answered annotates its argument with it. Only these three methods are common to all of them: a history
    has no `to_csv` and an alerts result no `to_target`, and `to_format` raises `UnknownFormatError` for a format
    the result does not have. `isinstance(result, FormattableResult)` tells whether an object has the three methods.
    """

    def to_dict(self, *, with_metadata: bool = False) -> Mapping[str, object]:
        """Give the data as a dictionary, with the `metadata` block where `with_metadata` asks for it."""
        ...

    def to_json(self, *, with_metadata: bool = False, indent: int | bool | None = 4) -> str:
        """Give the data as JSON; `indent` is a number of spaces, `True` is 4, `False` or `None` is one line."""
        ...

    def to_format(self, fmt: str, **kwargs: Any) -> str | bytes:  # noqa: ANN401
        """Give the data in the format named by `fmt`, in any case, with the arguments the format takes."""
        ...


# The dictionaries the results return, under names a caller can import to annotate a function that takes
# or returns one (GH-3046). The classes keep their leading underscore: the REST API's OpenAPI components
# are named after them, and `/api/v1` freezes those names.
ResultMetadata = _ResultMetadata
#: the small block of the results that are not those of a request to a timeseries network (alerts, storm cells, KOSTRA)
ProviderMetadata = _Metadata
StationsDict = _StationsDict
StationsOgcFeatureCollection = _StationsOgcFeatureCollection
ValuesDict = _ValuesDict
ValuesOgcFeatureCollection = _ValuesOgcFeatureCollection
InterpolatedValuesDict = _InterpolatedValuesDict
InterpolatedValuesOgcFeatureCollection = _InterpolatedValuesOgcFeatureCollection
SummarizedValuesDict = _SummarizedValuesDict
SummarizedValuesOgcFeatureCollection = _SummarizedValuesOgcFeatureCollection
HistoryDict = _HistoryDict

__all__ = [
    "FormattableResult",
    "HistoryDict",
    "HistoryResult",
    "InterpolatedValuesDict",
    "InterpolatedValuesOgcFeatureCollection",
    "InterpolatedValuesResult",
    "ProviderMetadata",
    "ResultMetadata",
    "StationsDict",
    "StationsFilter",
    "StationsOgcFeatureCollection",
    "StationsResult",
    "SummarizedValuesDict",
    "SummarizedValuesOgcFeatureCollection",
    "SummarizedValuesResult",
    "ValuesDict",
    "ValuesOgcFeatureCollection",
    "ValuesResult",
]
