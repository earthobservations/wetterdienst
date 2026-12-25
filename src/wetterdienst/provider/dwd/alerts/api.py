# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""API for DWD CAP weather alerts (warnings).

DWD publishes its public warnings as zipped Common Alerting Protocol (CAP) v1.2 documents at
https://opendata.dwd.de/weather/alerts/cap/ . This module exposes the DWD full-snapshot products
(one CAP file per active warning) on community (Gemeinde) or district (Landkreis) basis and
flattens each alert into a single row, including a GeoJSON ``MultiPolygon`` geometry.

Alerts do not fit the station/timeseries model, so -- like ``DwdRadarValues`` -- this is a
standalone request class returning its own result object rather than a ``TimeseriesRequest``.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import re
import zipfile
import zlib
from typing import TYPE_CHECKING, Any, ClassVar, Literal, Never, cast
from zoneinfo import ZoneInfo

import polars as pl

from wetterdienst.exceptions import (
    DownloadError,
    InvalidTimeIntervalError,
    MetaFileFormatError,
    MetaFileNotFoundError,
    RequestError,
)
from wetterdienst.io.export import render_data_format
from wetterdienst.io.sinks import write_alerts_to_target
from wetterdienst.metadata.cache import CacheExpiry
from wetterdienst.model.metadata import Extent, ProviderTerms
from wetterdienst.model.result import describe_provider
from wetterdienst.provider.dwd.alerts.metadata import (
    DWD_ALERTS_BASE_URL,
    DwdWeatherAlertGranularity,
    DwdWeatherAlertLanguage,
)
from wetterdienst.provider.dwd.alerts.parser import parse_cap_alert
from wetterdienst.provider.dwd.alerts.place import check_name, check_point, is_for_place, names_match
from wetterdienst.provider.dwd.metadata import _METADATA
from wetterdienst.settings import Settings
from wetterdienst.util.archive import check_zip, read_unpacked
from wetterdienst.util.datetime import format_timestamp, refuse_span_with_offset, timestamps_to_string
from wetterdienst.util.json_util import dumps_json, json_indent
from wetterdienst.util.network import download_file, dropping_unreadable_downloads, list_remote_directory_fsspec
from wetterdienst.util.response_warnings import RESPONSE_WARNING_RECORD, record_response_warning
from wetterdienst.util.url import ConnectionString, redact_password

if TYPE_CHECKING:
    from io import BytesIO

    from wetterdienst.model.result import ProviderMetadata

log = logging.getLogger(__name__)

#: the code of the warning that tells a request for a place that no warning of the snapshot is for it: an answer, not
#: a failure, which a caller who reads `alerts: []` alone would take for the one or the other
NO_ALERTS_FOR_PLACE = "no-alerts-for-place"
#: the code of the warning an MCP tool's answer carries when `name` matches no area of any warning in force
#: (GH-4338): a name that found nothing to filter by, which is no all-clear for the place. Told by the tool's request
#: only, as `answer-truncated` is; the REST API, the command line and the library tell `no-alerts-for-place` alone
NO_AREA_MATCHED = "no-area-matched"


def no_area_matched_message(name: str, *, point: bool = False) -> str:
    """Say that no area of any warning in force is named `name`, which is no all-clear for the place.

    With a `point` the advice is to drop the name, the point alone giving the warnings for the place; without one it is
    to ask by point.
    """
    advice = (
        "The point alone gives the warnings for the place: ask again without the name."
        if point
        else "Ask by point (`latitude` and `longitude`) to be sure."
    )
    return (
        f'No area of any warning in force is named {name!r}, so the name matched nothing. That is not "no warning" '
        "for the place: a place without a warning is in none of the lists, and a name that is not DWD's German "
        "('München', not 'Munich'; 'Stadt Kiel' is found by 'Kiel' or 'Stadt Kiel', not 'Kiel, Stadt') is in none "
        f"either. {advice}"
    )


#: what the log says of it, with nothing of the place asked for (the point is a location of the requester)
_NO_ALERTS_FOR_PLACE_LOG = "no warning of the snapshot is for the requested place"

# The most a snapshot may unpack to. The largest unpacks to 35 MB (the multilingual district file, on a quiet day);
# 256 MiB is seven times that.
_MAX_UNPACKED_BYTES = 256 * 1024**2

# The alert row columns whose values are nested structures; stored as JSON strings in the DataFrame
# but returned as native objects by ``to_dict``/``to_ogc_feature_collection``.
_JSON_COLUMNS = ("parameters", "geometry", "translations")

# List-valued alert row columns.
_LIST_COLUMNS = ("groups", "warncell_ids", "area_names")

# Column order / schema of the flat alert DataFrame (``.df``).
_SCHEMA = {
    "alert_id": pl.String,
    "status": pl.String,
    "msg_type": pl.String,
    "category": pl.String,
    "event": pl.String,
    "event_code": pl.String,
    "groups": pl.List(pl.String),
    "response_type": pl.String,
    "urgency": pl.String,
    "severity": pl.String,
    "certainty": pl.String,
    "effective": pl.Datetime(time_unit="us", time_zone="UTC"),
    "onset": pl.Datetime(time_unit="us", time_zone="UTC"),
    "expires": pl.Datetime(time_unit="us", time_zone="UTC"),
    "sent": pl.Datetime(time_unit="us", time_zone="UTC"),
    "headline": pl.String,
    "description": pl.String,
    "instruction": pl.String,
    "sender_name": pl.String,
    "web": pl.String,
    "contact": pl.String,
    "area_color": pl.String,
    "parameters": pl.String,
    "warncell_ids": pl.List(pl.String),
    "area_names": pl.List(pl.String),
    "geometry": pl.String,
    "references": pl.String,
    "language": pl.String,
    # the further `<info>` blocks of the message (the other languages of `mul`), JSON text: [{"language": ..., + the
    # fields that differ from the first block's}, ...], `[]` for a message of one block (GH-3801)
    "translations": pl.String,
}


class DwdWeatherAlertResult:
    """Result of a :class:`DwdWeatherAlertRequest`, wrapping the parsed alerts as a polars DataFrame."""

    def __init__(
        self,
        df: pl.DataFrame,
        *,
        granularity: DwdWeatherAlertGranularity,
        language: DwdWeatherAlertLanguage,
        snapshot: dt.datetime | None = None,
        snapshot_updated_at: dt.datetime | None = None,
        name_matched: bool | None = None,
        latitude: float | None = None,
        longitude: float | None = None,
        name: str | None = None,
        timestamp: dt.datetime | None = None,
        no_alerts_for_place: str | None = None,
    ) -> None:
        """Initialize the result.

        Args:
            df: the flat alert DataFrame following ``_SCHEMA`` (nested fields JSON-encoded).
            granularity: the requested granularity.
            language: the requested language.
            snapshot: production time (UTC) of the selected snapshot, or ``None`` for the latest one.
            snapshot_updated_at: the newest ``sent`` of every warning of the snapshot, which a request for a place
                gives because ``df`` holds only the warnings for it; ``None`` (the default) for ``df`` being the
                whole snapshot, whose own newest ``sent`` it is.
            name_matched: whether any warning of the whole snapshot has an area of the ``name`` asked for, which ``df``
                (the warnings for the place) cannot tell; ``None`` (the default) for a request without a name, and for
                a snapshot without a warning, where nothing could match.
            latitude: the latitude of the point the request asked for, ``None`` for a request without one.
            longitude: the longitude of that point.
            name: the name the request asked for (as the request read it), ``None`` for a request without one.
            timestamp: the instant the request asked a snapshot for, ``None`` for the latest. The place and the
                instant are what the compact text says of what was asked (GH-4622); the JSON has none of the four.
            no_alerts_for_place: the words of the ``no-alerts-for-place`` warning where no warning of the snapshot is
                for the place asked for, ``None`` otherwise. The REST API and the command line record it for the
                response; the library has no response, so the result carries it and ``to_compact`` writes it.

        """
        self.snapshot_updated_at = snapshot_updated_at
        self.name_matched = name_matched
        self.latitude = latitude
        self.longitude = longitude
        self.name = name
        self.timestamp = timestamp
        self.no_alerts_for_place = no_alerts_for_place
        self.df = df
        self.granularity = granularity
        self.language = language
        self.snapshot = snapshot

    @property
    def data_updated_at(self) -> dt.datetime | None:
        """When DWD last said anything of the warnings it published: the newest `sent` of the snapshot (GH-2567).

        The `sent` of a CAP message is the time DWD issued it, an update of a warning being a new message, so the
        newest of them is the "date of the most recent update" of the data read. It is stated in the body of each
        warning, not read off the file the snapshot came in. It is that of the **whole snapshot**, also for a request
        for a place (`DwdWeatherAlertRequest` with a point or a name) whose answer holds a few warnings, or none: it
        says how current the data is that was checked, and a `timestamp` taken from it reads the same snapshot.
        `None` for a snapshot without a warning.
        """
        if self.snapshot_updated_at is not None:
            return self.snapshot_updated_at
        sent = self.df.get_column("sent").drop_nulls()
        return None if sent.is_empty() else cast("dt.datetime", sent.max())

    def _alerts(self) -> list[dict[str, Any]]:
        """Return the alert rows with nested fields (parameters, geometry, translations) decoded to native objects."""
        alerts = []
        for row in self.df.iter_rows(named=True):
            alert = dict(row)
            for column in _JSON_COLUMNS:
                alert[column] = json.loads(row[column]) if row[column] is not None else None
            for column in ("effective", "onset", "expires", "sent"):
                value: dt.datetime | None = row[column]
                alert[column] = format_timestamp(value) if value is not None else None
            alerts.append(alert)
        return alerts

    def _metadata(self) -> ProviderMetadata:
        """Give the `metadata` block that `with_metadata` adds: the provider, this library and the date of the data.

        The block of the other results, from the terms of the network; the REST API answers with a fuller one.
        """
        return describe_provider(DwdWeatherAlertRequest.terms, self.data_updated_at)

    def to_dict(self, *, with_metadata: bool = False) -> dict[str, Any]:
        """Return the alerts as ``{"snapshot": ..., "alerts": [...]}`` with nested geometry/parameters/translations.

        ``snapshot`` is the UTC production time (ISO string) of the selected snapshot, or ``None``
        for the latest one, so callers can tell which point-in-time snapshot they received.

        Args:
            with_metadata: whether to put the ``metadata`` block (provider, producer and the date of the data) first

        """
        data: dict[str, Any] = {
            "snapshot": format_timestamp(self.snapshot) if self.snapshot is not None else None,
            "alerts": self._alerts(),
        }
        return {"metadata": self._metadata(), **data} if with_metadata else data

    def to_json(self, indent: int | bool | None = False, *, with_metadata: bool = False) -> str:  # noqa: FBT001, FBT002
        """Return the alerts as a JSON string.

        Args:
            indent: a number of spaces, ``True`` for 4, ``False`` or ``None`` (the default) for one line, as the
                ``indent`` of the other results' ``to_json``
            with_metadata: whether to put the ``metadata`` block first

        """
        return dumps_json(self.to_dict(with_metadata=with_metadata), indent=json_indent(indent), ensure_ascii=False)

    def to_ogc_feature_collection(self, *, with_metadata: bool = False) -> dict[str, Any]:
        """Return the alerts as a GeoJSON ``FeatureCollection``.

        Each alert becomes a ``Feature`` whose geometry is its ``MultiPolygon`` (``null`` when the
        alert only carries entity/``WARNCELLID`` areas without polygons) and whose properties are the
        remaining alert fields.

        Args:
            with_metadata: whether to carry the ``metadata`` block as a foreign member after ``type``, as the REST API
                does (RFC 7946, 6.1)

        """
        features = []
        for alert in self._alerts():
            geometry = alert.pop("geometry")
            features.append({"type": "Feature", "geometry": geometry, "properties": alert})
        # "snapshot" is a GeoJSON foreign member carrying the selected snapshot's UTC production time.
        return {
            "type": "FeatureCollection",
            **({"metadata": self._metadata()} if with_metadata else {}),
            "snapshot": format_timestamp(self.snapshot) if self.snapshot is not None else None,
            "features": features,
        }

    def to_geojson(self, indent: int | bool | None = False, *, with_metadata: bool = False) -> str:  # noqa: FBT001, FBT002
        """Return the alerts as a GeoJSON ``FeatureCollection`` string.

        Args:
            indent: a number of spaces, ``True`` for 4, ``False`` or ``None`` (the default) for one line
            with_metadata: whether to carry the ``metadata`` block as a foreign member

        """
        return dumps_json(
            self.to_ogc_feature_collection(with_metadata=with_metadata),
            indent=json_indent(indent),
            ensure_ascii=False,
        )

    def to_compact(self) -> str:
        """Return the alerts as compact text: a header and a table of the warnings, with their areas (GH-4622).

        The header says whose data it is (provider, licence, credit line, what wetterdienst did), what was asked
        (``granularity``, ``language`` and the point or name of the request), which snapshot it is of, and every warning
        of the answer; the table ``alerts`` is a row for each warning with its event, severity, urgency, certainty,
        times, headline, description and instruction, and the tables ``areas``, ``parameters``, ``translations`` and
        ``geometry`` are those of each warning that has any, keyed by the number of its row. It holds every field of
        ``to_dict()`` and of the ``metadata`` block of the REST answer, but for ``retrieved_at`` (to the minute) and
        the producer's ``repository`` and ``documentation``, which the header words more shortly. The grammar is in
        ``docs/usage/compact.md``.

        Returns:
            The text, UTF-8, ending with a line ``# end rows=N``, N the warnings.

        """
        from wetterdienst.ui.render import render_alerts  # noqa: PLC0415

        return render_alerts(self, "compact")[0]

    def to_csv(self) -> str:
        """Return the flat alert DataFrame as CSV.

        List columns are comma-joined and the ``parameters``/``geometry``/``translations`` structures stay
        JSON-encoded, since CSV cannot represent nested data.
        """
        df = timestamps_to_string(self.df.with_columns(pl.col(column).list.join(",") for column in _LIST_COLUMNS))
        return df.write_csv()

    def to_format(self, fmt: str, **kwargs: Any) -> str:  # noqa: ANN401
        """Render the result in the requested format (``json``, ``geojson``, ``csv`` or ``compact``), in any case.

        Like ``to_format`` of the other results, it takes the one set of arguments a caller builds for every format and
        gives each format those it takes: ``with_metadata`` and ``indent`` to JSON and GeoJSON, none to CSV (it has no
        place for the ``metadata`` block).

        Args:
            fmt: the format, in any case
            **kwargs: ``with_metadata`` and ``indent``, as ``to_json`` takes them

        Raises:
            UnknownFormatError: ``fmt`` is none of the four. It is a ``ValueError`` and a ``KeyError``.
            TypeError: an argument that no format takes.

        """
        return render_data_format(self, fmt, kwargs, only=("json", "geojson", "csv", "compact"))

    def to_target(
        self,
        target: str,
        *,
        if_exists: Literal["replace", "append", "fail", "skip"] = "replace",
        with_metadata: bool = False,
        pretty: bool = False,
    ) -> None:
        """Write the alerts to a file: JSON, GeoJSON or CSV, by the extension of the target.

        A file holds what the REST API answers for the format (``render_alerts``), on one line unless ``pretty``:

        - ``file://alerts.json``: ``{"metadata": ..., "snapshot": ..., "alerts": [...]}``, an alert with its areas,
          parameters, translations and geometry nested as they are in ``to_dict``
        - ``file://alerts.geojson``: the ``FeatureCollection`` of ``to_geojson``, with ``metadata`` as a foreign member
        - ``file://alerts.csv``: the text of ``to_csv``, bare, a row for each alert: its areas are the comma-joined
          ``warncell_ids`` and ``area_names``, its ``parameters``, ``translations`` and ``geometry`` JSON text, its
          times ISO strings

        A snapshot without a warning is written as it is (an empty ``alerts`` list and the block in a JSON file, a CSV
        of the header alone), so a file that a schedule rewrites does not keep the warnings of the run before. The
        ``metadata`` block (provider, licence, credit line and the date of the data) is in a JSON and a GeoJSON file,
        and ``with_metadata`` writes it beside any file as ``<file>.metadata.json``, which is how a CSV file gets it.
        A database target is refused: an alert is nested, and there is no table for it yet.

        Args:
            target: ``file://`` and a path, ending in ``.json``, ``.geojson`` or ``.csv``
            if_exists: ``replace`` (default), ``fail`` or ``skip``; ``append`` is refused for a file
            with_metadata: write ``<file>.metadata.json`` beside the file
            pretty: indent a JSON or GeoJSON file with 4 spaces (a district snapshot is 614 KB on one line, 3.7 MB so)

        Raises:
            ExportRefusedError: a target that is no file of those three types, ``append``, a file that exists under
                ``fail``, or ``with_metadata`` for a database target.

        """
        connspec = ConnectionString(target)
        log.info(f"Exporting {self.df.height} alerts to {redact_password(target)}")
        write_alerts_to_target(self, target, connspec, if_exists, with_metadata=with_metadata, pretty=pretty)


class DwdWeatherAlertRequest:
    """API for DWD CAP weather alerts (warnings).

    Fetches a DWD warning snapshot (all warnings active at a point in time) for a given granularity
    and language and parses it into a :class:`DwdWeatherAlertResult`. By default the latest snapshot
    is used; a ``timestamp`` selects a historical snapshot from DWD's rolling ~48-hour archive instead.

    A snapshot is every warning of Germany (hundreds of KB, over a megabyte when many are out). ``latitude`` and
    ``longitude``, and ``name``, keep the warnings for one place (:mod:`wetterdienst.provider.dwd.alerts.place`):
    without them the result is unchanged.
    """

    # how `Wetterdienst.discover()` lists the network, which is no timeseries network and has no metadata model: the
    # name and the country are the provider's, the url is where the warnings are published
    listing: ClassVar = {
        "name_short": _METADATA["name_short"],
        "country": _METADATA["country"],
        "kind": "alerts",
        "url": DWD_ALERTS_BASE_URL,
    }

    # who published the products and under which terms, which an answer about them names as a network with a
    # metadata model does through its `MetadataModel` (GH-3059)
    terms: ClassVar = ProviderTerms(
        name_local=_METADATA["name_local"],
        name_english=_METADATA["name_english"],
        country=_METADATA["country"],
        country_code=_METADATA["country_code"],
        copyright="© Deutscher Wetterdienst (DWD), weather warnings (CAP)",
        license=_METADATA["license"],
        attribution=_METADATA["attribution"],
        url=DWD_ALERTS_BASE_URL,
        # the warnings are issued for the communes and districts of Germany, and for the sea around its coast
        # (declared from the documentation of DWD, no station list to hold it to)
        extent=Extent(scope="national", continents=["europe"], country_codes=["DE"], bbox=[3.0, 47.0, 16.0, 56.0]),
    )

    def __init__(
        self,
        *,
        granularity: str | DwdWeatherAlertGranularity = DwdWeatherAlertGranularity.COMMUNITY,
        language: str | DwdWeatherAlertLanguage = DwdWeatherAlertLanguage.ENGLISH,
        timestamp: str | dt.datetime | None = None,
        settings: Settings | None = None,
        latitude: float | None = None,
        longitude: float | None = None,
        name: str | None = None,
        **kwargs: Never,
    ) -> None:
        """Initialize the request.

        Args:
            granularity: ``community`` (per Gemeinde, default) or ``district`` (per Landkreis).
            language: one of ``de``, ``en`` (default), ``es``, ``fr``, ``mul``. A ``mul`` alert has the fields of its
                first (German) language and the other seven as ``translations``.
            timestamp: point in time to select the active-warnings snapshot for. ``None`` (default)
                uses the latest snapshot. Otherwise the newest snapshot produced at or before it is
                used; it must fall within DWD's rolling ~48-hour window. A naive datetime or ISO
                string is interpreted as UTC.
            settings: settings for the request.
            latitude: with ``longitude``, keep the warnings whose area polygons contain this point (WGS84 degrees); a
                point on the edge of a polygon is inside. A warning that has no polygon (one for the sea, given by
                its areas alone) is never for a point: ask for it by ``name``.
            longitude: the longitude of the point; it is given with ``latitude``, or not at all.
            name: keep the warnings with an area of this name (the words of it, in any case: ``Kiel`` is ``Stadt
                Kiel``, not ``Kielstau``) or of this warn cell id (``101002000``, or its 8-digit key ``01002000``). With
                a point, a warning must be for both. An empty name is none; one of only whitespace is a
                ``RequestError``.
            kwargs: none is taken; ``date``, the old name of ``timestamp`` (GH-2438), is refused
                with an error naming it.

        """
        if "date" in kwargs:
            msg = "date was renamed to timestamp"
            raise TypeError(msg)
        if kwargs:
            # in Python's own words
            msg = (
                f"{DwdWeatherAlertRequest.__init__.__qualname__}() got an unexpected keyword argument "
                f"{next(iter(kwargs))!r}"
            )
            raise TypeError(msg)
        self.granularity = self._parse_granularity(granularity)
        self.language = self._parse_language(language)
        self.timestamp = self._parse_timestamp(timestamp)
        self.settings = settings or Settings()
        check_point(latitude, longitude)
        self.latitude = latitude
        self.longitude = longitude
        # an empty name (a query parameter that is present and empty) is no filter, as an empty timestamp is none; one
        # of only whitespace is refused, as it is neither every warning nor no name
        self.name = check_name(name)

    def __repr__(self) -> str:
        """Return a string representation of the request."""
        return (
            f"DwdWeatherAlertRequest(granularity={self.granularity.value}, "
            f"language={self.language.value}, "
            f"timestamp={self.timestamp.isoformat() if self.timestamp else None}, "
            f"latitude={self.latitude}, longitude={self.longitude}, name={self.name!r})"
        )

    @property
    def _has_place(self) -> bool:
        """Tell whether the request names a place (a point, a name, or both), `False` for the whole snapshot."""
        return self.latitude is not None or self.name is not None

    def _none_for_place(self, alerts: list[dict[str, Any]]) -> str:
        """Say that no warning is for the place, in the words of what was asked: a point, a name, or both.

        `alerts` are the warnings of the snapshot, none of them for the place. A snapshot without one is a true
        all-clear, said so. A point that no polygon contains is that nothing in force covers it, except for the warnings
        with no polygon (the sea, in the community product), which a point cannot find and a name or the district
        product can. A name that matches no area is not an all-clear: the names are DWD's German ones, so `Munich`
        matches none while `München` does. With both, each is counted for itself, as it is no warning that has both.
        """
        point = f"the point {self.latitude}, {self.longitude}"
        asked = {
            (True, False): point,
            (False, True): f"an area named {self.name!r}",
            (True, True): f"{point} and an area named {self.name!r}",
        }[(self.latitude is not None, self.name is not None)]
        if not alerts:
            return f"No warning is in force anywhere (the snapshot holds none), so none is for {asked}."
        others = f"{len(alerts)} are for other places"
        without_polygon = sum(not alert.get("geometry") for alert in alerts)
        sea = ""
        if without_polygon and self.latitude is not None:
            community = self.granularity is DwdWeatherAlertGranularity.COMMUNITY
            ask = "by name" + (", or with granularity=district" if community else "")
            sea = (
                f" {without_polygon} of them have no polygon (the sea), which a point cannot find: ask for them {ask}."
            )
        german = (
            "The names are DWD's German ones ('München', not 'Munich') and a place without a warning is in none, so "
            "check the spelling, or ask by point."
        )
        if self.name is None:
            covers = "no warning with a polygon covers it" if without_polygon else "nothing in force covers it"
            return (
                f"No warning of the snapshot has an area that contains {point} ({others}). That is the answer, not an "
                f"error: {covers}.{sea}"
            )
        if self.latitude is None:
            return f"No warning in force lists an area named {self.name!r} ({others}). {german}"
        by_point = sum(is_for_place(alert, latitude=self.latitude, longitude=self.longitude) for alert in alerts)
        by_name = sum(is_for_place(alert, name=self.name) for alert in alerts)

        def count(n: int, one: str, many: str) -> str:
            return f"{n} warning {one}" if n == 1 else f"{n} warnings {many}"

        told = (
            f"{count(by_point, 'contains the point', 'contain the point')} and "
            f"{count(by_name, 'lists the name', 'list the name')}, but none does both ({len(alerts)} in the snapshot)."
        )
        return f"No warning of the snapshot is for {asked}: {told}{sea}" + ("" if by_name else f" {german}")

    @staticmethod
    def _parse_granularity(granularity: str | DwdWeatherAlertGranularity) -> DwdWeatherAlertGranularity:
        if isinstance(granularity, DwdWeatherAlertGranularity):
            return granularity
        value = str(granularity).strip().lower()
        mapping = {
            "community": DwdWeatherAlertGranularity.COMMUNITY,
            "communeunion": DwdWeatherAlertGranularity.COMMUNITY,
            "commune": DwdWeatherAlertGranularity.COMMUNITY,
            "gemeinde": DwdWeatherAlertGranularity.COMMUNITY,
            "district": DwdWeatherAlertGranularity.DISTRICT,
            "landkreis": DwdWeatherAlertGranularity.DISTRICT,
        }
        try:
            return mapping[value]
        except KeyError as e:
            msg = f"granularity {granularity!r} not supported, use 'community' or 'district'"
            raise RequestError(msg) from e

    @staticmethod
    def _parse_language(language: str | DwdWeatherAlertLanguage) -> DwdWeatherAlertLanguage:
        if isinstance(language, DwdWeatherAlertLanguage):
            return language
        value = str(language).strip().lower()
        try:
            return DwdWeatherAlertLanguage(value)
        except ValueError as e:
            supported = ", ".join(item.value for item in DwdWeatherAlertLanguage)
            msg = f"language {language!r} not supported, use one of {supported}"
            raise RequestError(msg) from e

    @staticmethod
    def _parse_timestamp(timestamp: str | dt.datetime | None) -> dt.datetime | None:
        if timestamp is None:
            return None
        if isinstance(timestamp, str):
            # An empty/whitespace timestamp (e.g. from an omitted-but-present ``?timestamp=`` query
            # param) means "latest", not an invalid timestamp.
            timestamp = timestamp.strip()
            if not timestamp:
                return None
            refuse_span_with_offset(timestamp, "timestamp", RequestError)
            try:
                parsed = dt.datetime.fromisoformat(timestamp)
            except ValueError as e:
                raise RequestError(str(e)) from e
        else:
            parsed = timestamp
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=ZoneInfo("UTC"))
        return parsed.astimezone(ZoneInfo("UTC"))

    @property
    def _directory_url(self) -> str:
        """Return the URL of the snapshot directory for this granularity."""
        return f"{DWD_ALERTS_BASE_URL}/{self.granularity.product}/"

    @property
    def _filename_pattern(self) -> re.Pattern[str]:
        """Return a regex matching this granularity/language's timestamped snapshot filenames."""
        return re.compile(
            rf"Z_CAP_C_EDZW_(\d{{14}})_PVW_STATUS_PREMIUMDWD_{self.granularity.token}_{self.language.suffix}\.zip$",
        )

    @property
    def url(self) -> str:
        """Return the URL of the ``LATEST`` CAP snapshot zip for this granularity and language."""
        filename = f"Z_CAP_C_EDZW_LATEST_PVW_STATUS_PREMIUMDWD_{self.granularity.token}_{self.language.suffix}.zip"
        return f"{self._directory_url}{filename}"

    def _resolve_snapshot(self) -> tuple[str, dt.datetime | None]:
        """Resolve the request to a concrete snapshot ``(url, production_time)``.

        For a dateless request this is the ``LATEST`` alias (production time unknown -> ``None``).
        For a dated request the newest snapshot produced at or before ``timestamp`` is selected from
        the directory listing; the filename timestamps are UTC. Raises ``InvalidTimeIntervalError``
        (a ``ValueError``) if ``timestamp`` falls before DWD's rolling window (no snapshot at or
        before it is available), and ``MetaFileNotFoundError`` (a ``FileNotFoundError`` too) if the
        listing holds no snapshot at all, which is no date's doing, or if the directory is not there.
        """
        if self.timestamp is None:
            return self.url, None

        pattern = self._filename_pattern
        snapshots: list[tuple[dt.datetime, str]] = []
        try:
            entries = list_remote_directory_fsspec(self._directory_url, settings=self.settings)
        except FileNotFoundError as e:
            # a directory that is not there is DWD's to answer for (a 502), no defect of ours (GH-4203)
            msg = f"no weather-alerts directory at {self._directory_url}"
            raise MetaFileNotFoundError(msg) from e
        for entry in entries:
            match = pattern.search(entry["name"].rsplit("/", 1)[-1])
            if match:
                timestamp = dt.datetime.strptime(match.group(1), "%Y%m%d%H%M%S").replace(tzinfo=ZoneInfo("UTC"))
                snapshots.append((timestamp, entry["name"]))

        if not snapshots:
            msg = f"no weather-alerts snapshot listed at {self._directory_url}"
            raise MetaFileNotFoundError(msg)

        candidates = [(timestamp, name) for timestamp, name in snapshots if timestamp <= self.timestamp]
        if not candidates:
            earliest = min(timestamp for timestamp, _ in snapshots)
            msg = (
                f"no weather-alerts snapshot available at or before {self.timestamp.isoformat()} "
                f"(DWD only keeps a rolling ~48-hour window). earliest available is {earliest.isoformat()}."
            )
            raise InvalidTimeIntervalError(msg)

        timestamp, name = max(candidates)
        url = name if name.startswith("http") else f"{self._directory_url}{name.rsplit('/', 1)[-1]}"
        return url, timestamp

    def query(self) -> DwdWeatherAlertResult:
        """Download and parse the selected DWD warning snapshot (latest by default)."""
        url, snapshot = self._resolve_snapshot()
        # LATEST is a moving alias -> short TTL; a timestamped snapshot is immutable -> cache longer.
        ttl = CacheExpiry.FIVE_MINUTES if snapshot is None else CacheExpiry.TWELVE_HOURS
        log.info(f"acquiring weather alerts from {url}")
        file = download_file(
            url=url,
            cache_dir=self.settings.cache_dir,
            ttl=ttl,
            client_kwargs=self.settings.fsspec_client_kwargs,
            cache_disable=self.settings.cache_disable,
            use_certifi=self.settings.use_certifi,
        )
        # A download failure (e.g. HTTP 404 from a snapshot that rolled off the window between the
        # directory listing and this download, a timeout) is surfaced as content being an
        # Exception, raised as the `DownloadError` naming the file, its cause underneath. No
        # internet is raised as it is, naming the URL (GH-2640).
        file.raise_if_exception()
        content = file.content
        if isinstance(content, Exception):  # raised above
            raise content
        try:
            # GH-4957: a snapshot that is no archive, or one that does not read, is dropped from the cache, in which a
            # dated one is kept for 12 hours
            with dropping_unreadable_downloads():
                alerts = self._parse_archive(content, url)
            sent = [alert["sent"] for alert in alerts if alert.get("sent") is not None]
            snapshot_updated_at = max(sent) if sent else None
            name_matched = self._name_is_among(alerts)
            alerts, no_alerts_for_place = self._keep_place(alerts)
            df = self._build_dataframe(alerts)
        except zipfile.BadZipFile as e:
            raise DownloadError(url, "the snapshot is not a valid zip archive") from e
        except (ValueError, OverflowError, SyntaxError, EOFError, zlib.error) as e:
            # an alert whose time DWD wrote in a form the parser does not read, or one a datetime
            # cannot hold, an XML that does not parse (lxml's `XMLSyntaxError` is a `SyntaxError`) or
            # an archive member that does not inflate: the feed's, not the request's, whose own date
            # was converted already
            msg = f"weather alerts snapshot from {url} holds what the parser does not expect: {e}"
            raise MetaFileFormatError(msg) from e
        return DwdWeatherAlertResult(
            df=df,
            granularity=self.granularity,
            language=self.language,
            snapshot=snapshot,
            snapshot_updated_at=snapshot_updated_at,
            name_matched=name_matched,
            latitude=self.latitude,
            longitude=self.longitude,
            name=self.name,
            timestamp=self.timestamp,
            no_alerts_for_place=no_alerts_for_place,
        )

    def _name_is_among(self, alerts: list[dict[str, Any]]) -> bool | None:
        """Tell whether any warning of the snapshot has an area of the name asked for; `None` where there is no telling.

        There is none for a request without a name, or a snapshot without a warning (nothing is in force, so a name
        matches nothing and that is the all-clear `_none_for_place` says).
        """
        if self.name is None or not alerts:
            return None
        name = self.name
        return any(
            names_match(alert.get("area_names") or [], alert.get("warncell_ids") or [], name) for alert in alerts
        )

    def _keep_place(self, alerts: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], str | None]:
        """Keep the warnings for the place asked for, with why there are none; all of them for a request with no place.

        No warning for a place is an answer: it is told by the `no-alerts-for-place` warning of the response, with how
        many warnings the snapshot holds for other places, so that it is not taken for a failure or a filter that
        matched nothing by mistake.
        """
        if not self._has_place:
            return alerts, None
        kept = [
            alert
            for alert in alerts
            if is_for_place(alert, latitude=self.latitude, longitude=self.longitude, name=self.name)
        ]
        if not kept:
            message = self._none_for_place(alerts)
            # the log line is a fixed text: the message holds the point, which is the requester's own and is no business
            # of the server's log; the answer keeps it
            log.info(_NO_ALERTS_FOR_PLACE_LOG, extra={RESPONSE_WARNING_RECORD: NO_ALERTS_FOR_PLACE})
            record_response_warning(NO_ALERTS_FOR_PLACE, message)
            return kept, message
        return kept, None

    @staticmethod
    def _parse_archive(content: BytesIO, url: str) -> list[dict[str, Any]]:
        """Parse every CAP XML file inside the snapshot zip into an alert row.

        An empty archive (~22 bytes) means there are currently no active warnings. An archive that unpacks
        to more than `_MAX_UNPACKED_BYTES` is refused as a `DownloadError` naming ``url``.
        """
        alerts = []
        with zipfile.ZipFile(content) as archive:
            check_zip(archive, url=url, limit=_MAX_UNPACKED_BYTES)
            for name in archive.namelist():
                if not name.lower().endswith(".xml"):
                    continue
                with archive.open(name) as member:
                    alert = parse_cap_alert(read_unpacked(member, url=url, limit=_MAX_UNPACKED_BYTES))
                if alert is not None:
                    alerts.append(alert)
        return alerts

    @staticmethod
    def _build_dataframe(alerts: list[dict[str, Any]]) -> pl.DataFrame:
        """Build the flat alert DataFrame, JSON-encoding the nested (parameters, geometry, translations) fields."""
        if not alerts:
            return pl.DataFrame(schema=_SCHEMA)
        rows = []
        for alert in alerts:
            row = {column: alert.get(column) for column in _SCHEMA}
            for column in _JSON_COLUMNS:
                row[column] = (
                    json.dumps(alert.get(column), ensure_ascii=False) if alert.get(column) is not None else None
                )
            for column in _LIST_COLUMNS:
                row[column] = alert.get(column) or []
            # a message without an `<info>` has no translations either: `[]` on every row, never null
            row["translations"] = json.dumps(alert.get("translations") or [], ensure_ascii=False)
            rows.append(row)
        return pl.DataFrame(rows, schema=_SCHEMA)
