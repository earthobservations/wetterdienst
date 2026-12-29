# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""API for DWD's KOSTRA-DWD heavy-rainfall statistics: the table of the grid cell that holds a point.

KOSTRA has no time axis, and its "stations" would be a grid's cells (90,000 of them), so -- like
`DwdStormCellsRequest` -- this is a point lookup of its own and no `TimeseriesRequest`. DWD publishes one zipped
table per duration, each with a row for every cell of the grid and the columns `HN_<T>A` (depth, mm) and, of
KOSTRA-DWD-2020, `RN_<T>A` (intensity, l/(s ha)) and `UC_<T>A` (uncertainty, plus-minus percent) for the nine return
periods `T`. A lookup for one duration downloads that table alone; one without a duration downloads all of them at
once. The files are static (DWD wrote them in December 2022 and, of KOSTRA-DWD-2010R, in March 2020), so the cache
keeps them for a week.

Which version is read is a `KostraVersion` (`metadata.VERSIONS`), the one place that says where its tables are, how
they are laid out and what they hold, and a `Grid` (`grid.py`) that says which cell of them a point is in: nothing here
asks for a version by its name. A version that publishes fewer columns than the answer has (2010R: the depth alone)
leaves the others null, but for the intensity, which 2010R's answer derives from the depth and the duration (the
note of its answer says so).

The values come through `null_sentinels` like the readings of any provider: DWD's missing-value codes are `-99,9` (and
`-99` for the uncertainty) and are null. A cell is either all of its values or none of them in every table (checked for
all of the tables of both versions when this was written), so a cell without values is refused as
`LocationOutOfRangeError`, never answered as a table of nulls, and no value of an answer carries a `raw:` token. A cell
with some of its values missing is not what DWD publishes: a `MetaFileFormatError`, and not nulls with no text of the
source beside them.
"""

from __future__ import annotations

import io
import logging
import math
import zipfile
import zlib
from typing import TYPE_CHECKING, Any, ClassVar

import polars as pl

from wetterdienst.exceptions import LocationOutOfRangeError, MetaFileFormatError, RequestError
from wetterdienst.io.export import render_data_format
from wetterdienst.metadata.cache import CacheExpiry
from wetterdienst.model.metadata import Extent, ProviderTerms
from wetterdienst.model.quality_flags import null_sentinels
from wetterdienst.model.result import describe_provider
from wetterdienst.provider.dwd.kostra.metadata import (
    DEFAULT_VERSION,
    KINDS,
    VERSIONS,
    KostraVersion,
    intensity_of,
    version_of,
)
from wetterdienst.provider.dwd.metadata import _METADATA
from wetterdienst.settings import Settings
from wetterdienst.util.json_util import dumps_json, json_indent
from wetterdienst.util.network import File, download_file, download_files, drop_cached_file

if TYPE_CHECKING:
    import datetime as dt

    from wetterdienst.model.result import ProviderMetadata
    from wetterdienst.provider.dwd.kostra.grid import Cell

log = logging.getLogger(__name__)

#: how long the files are kept in the cache: they are static (December 2022 and March 2020), so as long as the cache
#: keeps a file without asking again
_EXPIRY = CacheExpiry.ONE_WEEK

#: the most a table may hold once it is unzipped (the real ones are about 13 MB), against a file that is no table
_MAX_TABLE_BYTES = 64 * 1024 * 1024

#: the columns of the table of an answer, one row for each duration and return period
_SCHEMA: dict[str, Any] = {
    "duration_minutes": pl.Int64,
    "return_period_years": pl.Int64,
    "depth_mm": pl.Float64,
    "intensity_l_s_ha": pl.Float64,
    "uncertainty_percent": pl.Float64,
}


def _terms_of(version: KostraVersion) -> ProviderTerms:
    """Give the terms of a version: DWD's licence and credit line, and the notice, address and extent of the version."""
    return ProviderTerms(
        name_local=_METADATA["name_local"],
        name_english=_METADATA["name_english"],
        country=_METADATA["country"],
        country_code=_METADATA["country_code"],
        copyright=version.copyright,
        license=_METADATA["license"],
        attribution=_METADATA["attribution"],
        url=version.base_url,
        extent=Extent(scope="national", continents=["europe"], country_codes=["DE"], bbox=list(version.values_bbox)),
    )


class DwdKostraResult:
    """Result of a :class:`DwdKostraRequest`: the table of one grid cell, a row for each duration and return period."""

    def __init__(
        self,
        df: pl.DataFrame,
        cell: Cell,
        *,
        data_updated_at: dt.datetime | None = None,
        kostra_version: KostraVersion | None = None,
    ) -> None:
        """Initialize the result.

        Args:
            df: the table, with the columns of the answer (``duration_minutes``, ``return_period_years``,
                ``depth_mm``, ``intensity_l_s_ha`` and ``uncertainty_percent``).
            cell: the grid cell the table is of.
            data_updated_at: when DWD wrote the newest of the files the table was read from (their ``Last-Modified``).
            kostra_version: the version of KOSTRA-DWD the table is of; the default version if not given.

        """
        self.df = df
        self.cell = cell
        self.data_updated_at = data_updated_at
        self.declaration = kostra_version or VERSIONS[DEFAULT_VERSION]

    @property
    def version(self) -> str:
        """Name the version of the statistics as a request does (``2020``, ``2010R``)."""
        return self.declaration.version

    @property
    def edition(self) -> str:
        """Name the edition of the statistics, as DWD does."""
        return self.declaration.edition

    def _cell(self) -> dict[str, Any]:
        """Describe the cell: DWD's `INDEX_RC`, its row and column, and the position of its centre and corners."""
        latitude, longitude = self.cell.centre
        return {
            "index_rc": self.cell.index_rc,
            "row": self.cell.row,
            "column": self.cell.column,
            "latitude": round(latitude, 6),
            "longitude": round(longitude, 6),
            "corners": [[round(lat, 6), round(lon, 6)] for lat, lon in self.cell.corners],
        }

    def _metadata(self) -> ProviderMetadata:
        """Give the `metadata` block that `with_metadata` adds: the provider, this library and the date of the data."""
        return describe_provider(
            DwdKostraRequest.terms_of(self.declaration), self.data_updated_at, calculated=self.declaration.note
        )

    def to_dict(self, *, with_metadata: bool = False) -> dict[str, Any]:
        """Return the answer as ``{"version": ..., "edition": ..., "cell": {...}, "values": [...]}``.

        Args:
            with_metadata: whether to put the ``metadata`` block (provider, producer and the date of the data) first

        """
        data: dict[str, Any] = {
            "version": self.version,
            "edition": self.edition,
            "cell": self._cell(),
            "values": self.df.to_dicts(),
        }
        return {"metadata": self._metadata(), **data} if with_metadata else data

    def to_json(self, indent: int | bool | None = False, *, with_metadata: bool = False) -> str:  # noqa: FBT001, FBT002
        """Return the answer as a JSON string.

        Args:
            indent: a number of spaces, ``True`` for 4, ``False`` or ``None`` (the default) for one line
            with_metadata: whether to put the ``metadata`` block first

        """
        return dumps_json(self.to_dict(with_metadata=with_metadata), indent=json_indent(indent), ensure_ascii=False)

    def to_csv(self) -> str:
        """Return the table as CSV, a row each; it holds neither the cell nor the metadata, which JSON does."""
        return self.df.write_csv()

    def to_compact(self) -> str:
        """Return the answer as compact text: a header and the table of the cell (GH-4622).

        The header says whose the data is (the provider, the licence, the credit line and the notice of the version),
        which version of KOSTRA-DWD it is and which cell (``index_rc``, row, column, the position of its centre and its
        corners), what wetterdienst did to the data and the warnings; the table ``values`` has a row for each
        duration and return period with ``depth_mm``, ``intensity_l_s_ha`` and ``uncertainty_percent`` (left out where
        the version has none). It leaves out of the REST answer ``retrieved_at``'s seconds, the producer's
        ``repository`` and ``documentation``, the ``crs``, the provider's ``name_local`` and ``country`` and the
        licence's ``name`` (the header has its SPDX identifier and the URL of its terms, as for ``values``); the rest
        is in the text. The grammar is in ``docs/usage/compact.md``.

        Returns:
            The text, UTF-8, ending with a line ``# end rows=N``, N the rows of the table.

        """
        from wetterdienst.ui.render import compact_kostra  # noqa: PLC0415
        from wetterdienst.ui.response_metadata import kostra_metadata, metadata_to_dict  # noqa: PLC0415

        return compact_kostra(self, metadata_to_dict(kostra_metadata(self)))

    def to_format(self, fmt: str, **kwargs: Any) -> str:  # noqa: ANN401
        """Render the result in the requested format (``json``, ``csv`` or ``compact``), in any case.

        Raises:
            UnknownFormatError: ``fmt`` is neither. It is a ``ValueError`` and a ``KeyError``.
            TypeError: an argument that no format takes.

        """
        return render_data_format(self, fmt, kwargs, only=("json", "csv", "compact"))


class DwdKostraRequest:
    """API for DWD's KOSTRA-DWD heavy-rainfall statistics at a point.

    Finds the cell of the version's grid that holds the point and reads its table: for each duration and return period
    the rainfall depth in mm (``HN``) and, of KOSTRA-DWD-2020 (the default, and the current one), the intensity in
    l/(s ha) (``RN``) and DWD's uncertainty in plus-minus percent (``UC``). KOSTRA-DWD-2020 has 22 durations (5 minutes
    to 7 days) and a grid of 5 km cells; its predecessor KOSTRA-DWD-2010R (``version="2010R"``) has 18 (5 minutes to
    72 hours), a grid of 8.15 km by 8.20 km cells and the depth alone (its intensity is derived). A ``duration`` reads
    that one table (0.7 MB); without it all of them are downloaded, which the cache keeps for a week.

    A point outside the grid, or in a cell DWD gives no values (the sea, a country around Germany), is refused with a
    :class:`~wetterdienst.exceptions.LocationOutOfRangeError`, not answered with an empty table.
    """

    # who published the files and under which terms, which an answer about them names as a network with a metadata
    # model does through its `MetadataModel`. The licence and the credit line are DWD's, as for every dataset of its
    # CDC; the notice, the address and the extent are the version's (`terms_of`), and this is those of the default
    terms: ClassVar[ProviderTerms] = _terms_of(VERSIONS[DEFAULT_VERSION])
    terms_of = staticmethod(_terms_of)

    def __init__(
        self,
        *,
        latitude: float,
        longitude: float,
        duration: int | None = None,
        return_period: int | None = None,
        version: str = DEFAULT_VERSION,
        settings: Settings | None = None,
    ) -> None:
        """Initialize the request. Every argument is a keyword: a latitude and a longitude are easily swapped.

        Args:
            latitude: the latitude of the point (WGS84 degrees).
            longitude: the longitude of the point (WGS84 degrees).
            duration: only this duration, in minutes: one of those of the version (KOSTRA-DWD-2020: 5, 10, 15, 20, 30,
                45, 60, 90, 120, 180, 240, 360, 540, 720, 1080, 1440, 2880, 4320, 5760, 7200, 8640 and 10080;
                KOSTRA-DWD-2010R stops at 4320). ``None`` (default) gives all of them, which reads a file each.
            return_period: only this return period, in years: 1, 2, 3, 5, 10, 20, 30, 50 or 100. ``None`` (default)
                gives all nine.
            version: the version of KOSTRA-DWD: ``2020`` (default, the current one) or ``2010R`` (in any case).
            settings: settings for the request.

        Raises:
            RequestError: a ``version``, ``duration`` or ``return_period`` DWD publishes none of (the message names the
                ones it does).
            LocationOutOfRangeError: a latitude or longitude that is no point on the globe, or a point outside the
                grid of the version.

        """
        self.declaration = version_of(version)
        if duration is not None and duration not in self.declaration.durations:
            msg = (
                f"duration {duration!r} is not one DWD publishes for {self.declaration.edition}, "
                f"use one of {', '.join(map(str, self.declaration.durations))} (minutes)"
            )
            raise RequestError(msg)
        if return_period is not None and return_period not in self.declaration.return_periods:
            msg = (
                f"return_period {return_period!r} is not one DWD publishes for {self.declaration.edition}, "
                f"use one of {', '.join(map(str, self.declaration.return_periods))} (years)"
            )
            raise RequestError(msg)
        self.latitude = latitude
        self.longitude = longitude
        # a duration of 60.0 is the one of 60 minutes, which names the file
        self.duration = None if duration is None else int(duration)
        self.return_period = None if return_period is None else int(return_period)
        self.version = self.declaration.version
        self.settings = settings or Settings()
        # refuses a point that is no point on the globe or is outside the grid, before anything is downloaded
        self.cell = self.declaration.grid.locate(latitude, longitude)

    def __repr__(self) -> str:
        """Return a string representation of the request."""
        return (
            f"DwdKostraRequest(latitude={self.latitude}, longitude={self.longitude}, duration={self.duration}, "
            f"return_period={self.return_period}, version={self.version!r})"
        )

    def query(self) -> DwdKostraResult:
        """Read the table of the cell that holds the point.

        Raises:
            LocationOutOfRangeError: the point is outside the grid, or its cell has no values.
            DownloadError: a table could not be downloaded (a 404, a timeout).
            ProviderRateLimitError: DWD answered a 429 for one of the tables, which is raised before any other failure.
            MetaFileFormatError: what came is no table laid out as DWD describes it: a page of a CDN's outage answered
                with a 200, a file that is no zip or is corrupt, or a cell with some of its values missing.

        """
        cell = self.cell
        declared = self.declaration
        durations = (self.duration,) if self.duration is not None else declared.durations
        files = self._download(durations)
        frames = []
        for duration, file in zip(durations, files, strict=True):
            fields = self._row_of(duration, file, cell)
            frames.append(self._frame_of(duration, fields))
        df = self._table_of(pl.concat(frames))
        # the columns the version publishes: the others are null by design, and no gap of the table
        published = [KINDS[kind] for kind in declared.published]
        expected = df.height * len(published)
        missing = sum(df.select(published).null_count().row(0))
        if missing and missing < expected:
            msg = (
                f"the cell {cell.index_rc} has {missing} of its {expected} values missing in the tables "
                f"of {declared.edition}: DWD gives a cell all its values or none"
            )
            raise MetaFileFormatError(msg)
        if missing:
            msg = (
                f"DWD gives no {declared.edition} values for the point {self.latitude}, {self.longitude}: its cell "
                f"({cell.index_rc}) is outside Germany and the border of about 10 km DWD covers."
            )
            raise LocationOutOfRangeError(msg)
        if self.return_period is not None:
            df = df.filter(pl.col("return_period_years") == self.return_period)
        updated = [file.last_modified for file in files if file.last_modified is not None]
        return DwdKostraResult(
            df=df, cell=cell, data_updated_at=max(updated) if updated else None, kostra_version=declared
        )

    def _download(self, durations: tuple[int, ...]) -> list[File]:
        """Download the tables of the durations, which one call does at once; a failure is raised as the error it is."""
        urls = [self.declaration.table_url(duration) for duration in durations]
        files = (
            [self._download_one(urls[0])]
            if len(urls) == 1
            else download_files(
                urls,
                cache_dir=self.settings.cache_dir,
                ttl=_EXPIRY,
                client_kwargs=self.settings.fsspec_client_kwargs,
                cache_disable=self.settings.cache_disable,
                use_certifi=self.settings.use_certifi,
            )
        )
        # a 429 is raised before any other failure: it is a limit the next request meets too, and must not be hidden
        # behind a 404 of another of the tables
        for file in files:
            if file.is_rate_limited:
                file.raise_if_exception()
        for file in files:
            file.raise_if_exception()
        return files

    def _download_one(self, url: str) -> File:
        return download_file(
            url=url,
            cache_dir=self.settings.cache_dir,
            ttl=_EXPIRY,
            client_kwargs=self.settings.fsspec_client_kwargs,
            cache_disable=self.settings.cache_disable,
            use_certifi=self.settings.use_certifi,
        )

    def _row_of(self, duration: int, file: File, cell: Cell) -> list[str]:
        """Read the fields of the row of the cell from a downloaded table.

        A file that does not read as a table is a `MetaFileFormatError`: DWD's, not the request's, and the copy of it
        the cache made is dropped, so that the next request asks DWD again and not the cache for a week. A copy that was
        kept by a request before (a page of an outage answered with a 200) is read once more before it is refused. The
        copy is dropped once in the cooldown, so a table that stays broken is not downloaded by every request (GH-5248).
        """
        try:
            return _read_row(file, cell, self.declaration)
        except MetaFileFormatError:
            self._drop(file.url)
            if not file.from_cache:
                raise
        # through the cache, which asks DWD only where no copy is held
        refetched = self._download_one(self.declaration.table_url(duration))
        refetched.raise_if_exception()
        try:
            return _read_row(refetched, cell, self.declaration)
        except MetaFileFormatError:
            self._drop(refetched.url)
            raise

    def _drop(self, url: str) -> None:
        """Delete the copy of a file the cache made, which is no table and would be served for a week."""
        drop_cached_file(
            url,
            cache_dir=self.settings.cache_dir,
            ttl=_EXPIRY,
            client_kwargs=self.settings.fsspec_client_kwargs,
            cache_disable=self.settings.cache_disable,
            use_certifi=self.settings.use_certifi,
        )

    def _frame_of(self, duration: int, fields: list[str]) -> pl.DataFrame:
        """Give the long frame of one table's row: a line for each column, with its duration."""
        columns = self.declaration.header[1:]
        return pl.DataFrame(
            {
                "duration_minutes": [duration] * len(columns),
                "column": columns,
                "text": fields[1:],
            },
            schema={"duration_minutes": pl.Int64, "column": pl.String, "text": pl.String},
        )

    def _table_of(self, long: pl.DataFrame) -> pl.DataFrame:
        """Turn the lines of the columns into the table of an answer: the codes of DWD's missing values are null.

        The decimal comma is a point first, which `null_sentinels` matches by number; the text DWD wrote in place of
        a value (`raw`) has no place in an answer, since a cell with a missing value is no answer (see the module). A
        column the version does not publish is null, but for the intensity of a version that derives it.
        """
        long = long.with_columns(
            pl.col("column").str.slice(0, 2).alias("kind"),
            pl.col("column").str.slice(3, 3).cast(pl.Int64).alias("return_period_years"),
            pl.col("text").str.replace(",", ".", literal=True),
        )
        value, _raw = null_sentinels(pl.col("text"), *self.declaration.sentinels())
        try:
            long = long.with_columns(value.cast(pl.Float64).alias("value"))
        except pl.exceptions.PolarsError as e:
            msg = f"a table of {self.declaration.edition} holds a value that is no number: {e}"
            raise MetaFileFormatError(msg) from e
        table = (
            long.with_columns(pl.col("kind").replace_strict(KINDS, return_dtype=pl.String).alias("name"))
            .pivot(on="name", index=["duration_minutes", "return_period_years"], values="value")
            .sort("duration_minutes", "return_period_years")
        )
        if self.declaration.derives_intensity:
            # a version whose tables hold the depth alone: the intensity is the depth over the duration, null where the
            # depth is (which a cell with values never has)
            table = table.with_columns(
                pl.struct("depth_mm", "duration_minutes")
                .map_elements(
                    lambda row: (
                        None if row["depth_mm"] is None else intensity_of(row["depth_mm"], row["duration_minutes"])
                    ),
                    return_dtype=pl.Float64,
                )
                .alias("intensity_l_s_ha")
            )
        absent = [pl.lit(None, dtype=pl.Float64).alias(name) for name in _SCHEMA if name not in table.columns]
        return table.with_columns(absent).select(list(_SCHEMA)).cast(pl.Schema(_SCHEMA))


def _read_row(file: File, cell: Cell, version: KostraVersion) -> list[str]:
    """Read the fields of the row of a cell from the zipped table of a duration, in the order of the header.

    Raises:
        MetaFileFormatError: the body is no zip (a page of an outage), is corrupt or compressed in a way the reader does
            not know, holds no single table, the table's header is not the one DWD describes, it has no row for the
            cell, or a value of that row is no number.

    """
    content = file.content
    if isinstance(content, Exception):  # raised by the caller
        raise content
    try:
        with zipfile.ZipFile(io.BytesIO(content.getvalue())) as archive:
            members = [info for info in archive.infolist() if info.filename.lower().endswith(".csv")]
            if len(members) != 1 or members[0].file_size > _MAX_TABLE_BYTES:
                msg = f"{file.url} holds no single KOSTRA table"
                raise MetaFileFormatError(msg)
            with archive.open(members[0]) as member:
                text = member.read(_MAX_TABLE_BYTES + 1)
            if len(text) > _MAX_TABLE_BYTES:
                msg = f"{file.url} holds a table larger than any of {version.edition}"
                raise MetaFileFormatError(msg)
    except (zipfile.BadZipFile, zlib.error, EOFError, NotImplementedError, RuntimeError) as e:
        # a page of a CDN's outage, a body cut short or flipped, a compression the reader does not know, or an
        # encrypted member: DWD's to answer for, whichever of the readers of the archive says so
        msg = f"{file.url} is no readable zip archive of a table"
        raise MetaFileFormatError(msg) from e
    text = text.removeprefix(b"\xef\xbb\xbf")
    head, _, _ = text.partition(b"\n")
    header = head.decode("utf-8", errors="replace").strip().split(";")
    expected = version.header
    if header != expected:
        msg = f"the table {file.url} has the columns {header[:3]}..., not those DWD describes"
        raise MetaFileFormatError(msg)
    # the rows are sorted by `INDEX_RC`, which a line of the table starts with: find it without parsing 90,000 rows
    start = text.find(b"\n" + cell.index_rc.encode() + b";")
    if start < 0:
        msg = f"the table {file.url} has no row for the cell {cell.index_rc}"
        raise MetaFileFormatError(msg)
    end = text.find(b"\n", start + 1)
    line = text[start + 1 : end if end >= 0 else len(text)]
    fields = line.decode("utf-8", errors="replace").strip().split(";")
    if len(fields) != len(expected):
        msg = f"the row of the cell {cell.index_rc} in {file.url} has {len(fields)} fields, not {len(expected)}"
        raise MetaFileFormatError(msg)
    _require_numbers(fields, expected, f"the row of the cell {cell.index_rc} in {file.url}")
    return fields


def _require_numbers(fields: list[str], header: list[str], where: str) -> None:
    """Refuse a row of which a value, after the cell id, is no finite number (DWD's `-99,9` is one)."""
    for column, text in zip(header[1:], fields[1:], strict=True):
        try:
            number = float(text.replace(",", "."))
        except ValueError:
            number = math.nan
        if not math.isfinite(number):
            msg = f"{where} holds a value that is no number: {column} {text!r}"
            raise MetaFileFormatError(msg)
