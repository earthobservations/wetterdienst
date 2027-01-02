# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Write a result to a target: the file writers by extension and the database sinks by scheme.

`ExportMixin.to_target` reads the connection string and hands the result to the sink `find_sink` names for it
(`write_to_target`). A file target is then written by the function `FILE_WRITERS` holds for its extension. Each writer
imports its dependency when it is used (`import_optional`).

A file of a format that can hold it carries the licence, the credit line and the date of its data (`SELF_DESCRIBING`:
Parquet, Zarr, NetCDF), and any other file gets them as a sidecar where the caller asks for it with `with_metadata`
(`io/file_metadata.py`, GH-3449).
"""

from __future__ import annotations

import functools
import logging
import os
import re
import string
import threading
from collections.abc import Callable, Generator, Mapping
from contextlib import contextmanager
from copy import copy
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal, get_args

import polars as pl
import polars.selectors as cs

from wetterdienst.exceptions import ExportRefusedError, MissingDependencyError
from wetterdienst.io.file_metadata import (
    SIDECAR_SUFFIX,
    block_attributes,
    metadata_block,
    require_block,
    write_sidecar,
)
from wetterdienst.util.extras import as_missing_dependency, import_optional, missing_dependency_message
from wetterdienst.util.json_util import dumps_json
from wetterdienst.util.url import ConnectionString, redact_password

if TYPE_CHECKING:
    from types import ModuleType

    import sqlalchemy
    from duckdb import DuckDBPyConnection

    from wetterdienst.io.export import ExportMixin
    from wetterdienst.provider.dwd.alerts.api import DwdWeatherAlertResult
    from wetterdienst.provider.dwd.storm_cells.api import DwdStormCellsResult

log = logging.getLogger(__name__)


#: what `to_target` does with a target that already exists
class TargetExistsError(ExportRefusedError):
    """The target already holds data and `if_exists='fail'` said to stop (GH-4856).

    An `ExportRefusedError` to every caller; its own class so that `TimeseriesValues.to_target` can tell a target
    that is there from a refusal of another kind, which `if_exists='skip'` must not swallow. Not public: a caller
    catches `ExportRefusedError`.
    """


IfExists = Literal["replace", "append", "fail", "skip"]

#: the words of `IfExists`, which a sink is only handed after `refuse_unknown_if_exists` has read them
IF_EXISTS: tuple[str, ...] = get_args(IfExists)

#: writes the result to the file at the path; the writer of a self-describing format takes the `attributes` to write
#: into the file as a keyword, and the other writers take none
FileWriter = Callable[..., None]

#: writes the result to the target: the result, the target as written, its reading and `if_exists`
Sink = Callable[["ExportMixin", str, ConnectionString, IfExists], None]


def _array_group(df: pl.DataFrame) -> str:
    """Name the group the array formats write into.

    For what the whole frame holds, not for whatever its first row happens to say: a wide frame
    merging the datasets of one resolution carries no dataset name at all, and an empty group
    would write the arrays into the store root, where a write clobbers every other group in it.
    """
    for column in ("dataset", "resolution"):
        if column in df.columns:
            names = df.get_column(column).cast(pl.String).drop_nulls().unique().sort().to_list()
            if names:
                return "_".join(names)
    return "data"


def _write_array_store(
    result: ExportMixin, filepath: str, *, netcdf: bool, attributes: Mapping[str, str] | None = None
) -> None:
    """Write the frame to a Zarr group or a NetCDF file, through xarray.

    The two share everything but their notion of time. NetCDF has a convention for it, so the
    timestamps stay timestamps and xarray writes them as CF units; Zarr keeps the ISO strings
    and the `datetime64` encoding that turns them back into the epoch nanoseconds a reader of
    an existing store expects, which is a contract this must not break.

    `attributes` are the licence, the credit line and the date of the data, written as the attributes of the group.
    """
    xarray = import_optional("xarray", "Writing Zarr and NetCDF", extra="export")

    engine = _netcdf_engine() if netcdf else None
    if netcdf and not engine:
        # no engine is a package that is not installed, and `h5netcdf` the one `export` carries
        raise MissingDependencyError(missing_dependency_message("Writing NetCDF", "h5netcdf", extra="export"))
    if not netcdf:
        # xarray imports it only when it writes the store
        import_optional("zarr", "Writing Zarr", extra="export")

    group = _array_group(result.df)
    df = result.df
    # a gap stays a gap: NaN in a number, and in a time `NaT`, which numpy reads out of the string below. A text column
    # has no NaN and holds an empty string, as it did. Zarr wrote -999 here (`fill_null(-999)` against
    # `TypeError: float() argument must be a string or a number, not 'NAType'`), which a reader took for a measurement:
    # an air temperature of -999 degrees, or a station 999 m below the sea. NetCDF kept its NaN all along
    # xarray encoding cannot handle a pandas Categorical (produced from Enum columns, which a caller
    # may have made of the frame's own), so cast them to String, and a list column is no more an array than it
    # is a CSV field. A `pl.Categorical` fails on its own: `Cannot interpret 'CategoricalDtype(...)' as a data type`
    df = join_list_columns(df).with_columns(pl.col(pl.Enum, pl.Categorical).cast(pl.String))
    # every timestamp the frame carries, in UTC without the zone: a stations frame has
    # `start_timestamp` and `end_timestamp` and no `timestamp`, and naming the values column alone (then
    # `date`) took it down with a missing column before it could be written at all
    df = df.with_columns(cs.datetime().dt.convert_time_zone("UTC").dt.replace_time_zone(None))

    if netcdf:
        log.info(f"Writing to NetCDF file '{filepath}'")
        dataset = xarray.Dataset.from_dataframe(df.to_pandas())
        dataset.attrs.update(attributes or {})
        dataset.to_netcdf(filepath, group=group, engine=engine)
        log.info(f"Wrote NetCDF file with variables={list(dataset.data_vars)}")
        return

    # the columns to read back as timestamps, taken before they are written as strings rather
    # than from a list of the names this library happens to use
    datetime_columns = df.select(cs.datetime()).columns
    pandas_df = df.with_columns(cs.datetime().dt.to_string("iso:strict").fill_null("NaT")).to_pandas()
    dataset = xarray.Dataset.from_dataframe(pandas_df)
    dataset.attrs.update(attributes or {})
    log.info(f"Converted to xarray Dataset. Size={dataset.sizes}")
    log.info(f"Writing to Zarr group '{filepath}'")
    store = dataset.to_zarr(
        filepath,
        mode="w",
        group=group,  # use dataset name as group name
        encoding={name: {"dtype": "datetime64[ns]"} for name in datetime_columns},
    )

    # Reporting.
    dimensions = store.get_dimensions()
    variables = list(store.get_variables().keys())
    log.info(f"Wrote Zarr file with dimensions={dimensions} and variables={variables}")
    log.info(f"Zarr Dataset Group info:\n{store.ds.info}")


def _driver_missing(e: ModuleNotFoundError, url: sqlalchemy.engine.URL) -> MissingDependencyError | None:
    """Say which driver a SQLAlchemy URL needs, when SQLAlchemy found it not installed.

    SQLAlchemy imports the DBAPI when it makes the engine, so the absence of a driver arrives as
    that module's `ModuleNotFoundError`. A bare `mysql://` is `mysqlclient`. A bare `postgresql://`
    is psycopg 3 where it imports, and psycopg2 where it does not on SQLAlchemy 2.0 (2.1 takes
    psycopg 3 itself), so where psycopg is not installed at all the absence of psycopg2 names
    psycopg, which is the driver the `postgresql` extra installs. A driver no extra installs
    (`pg8000`, `pyodbc`, a psycopg2 the target names, a psycopg that is installed but does not
    load) is named without an install line.

    Returns:
        The error to raise from `e`, or `None` where `e` is no absence of a package.

    """
    import importlib.util  # noqa: PLC0415

    what = "Writing to a SQL database"
    missing = as_missing_dependency(e, what)
    if (
        missing is not None
        and e.name == "psycopg2"
        and url.drivername == "postgresql"
        and importlib.util.find_spec("psycopg") is None
    ):
        return MissingDependencyError(missing_dependency_message(what, "psycopg"))
    return missing


def _psycopg_imports() -> bool:
    """Tell whether psycopg 3 imports: installed without a libpq to call, it does not."""
    import importlib  # noqa: PLC0415

    try:
        importlib.import_module("psycopg")
    except ImportError:
        return False
    return True


def _netcdf_engine() -> Literal["h5netcdf", "netcdf4"] | None:
    """Name an installed engine xarray can write NetCDF with, if there is one.

    Not scipy, which writes NetCDF3: that format has no groups, and every write here is grouped by
    the datasets the frame holds, so scipy answers with a bare `NotImplementedError` -- the very
    thing the engine check exists to replace.
    """
    import importlib.util  # noqa: PLC0415

    # the module to look for, and what xarray calls the engine that needs it: `netCDF4` is the
    # module, `netcdf4` the engine
    for module, engine in (("h5netcdf", "h5netcdf"), ("netCDF4", "netcdf4")):
        if importlib.util.find_spec(module):
            return engine
    return None


def join_list_columns(df: pl.DataFrame) -> pl.DataFrame:
    """Join a list column into one comma-separated field.

    The formats without a notion of a list -- CSV, spreadsheets, the array stores -- take
    `taken_station_ids` as text or not at all. Zarr and NetCDF failed on it with `can only convert
    an array of size 1 to a Python scalar`, so an interpolation could not be written to either.
    """
    list_columns = [name for name, dtype in df.schema.items() if isinstance(dtype, pl.List)]
    if not list_columns:
        return df
    return df.with_columns(pl.col(name).cast(pl.List(pl.String)).list.join(",") for name in list_columns)


def _write_csv(result: ExportMixin, filepath: str) -> None:
    """Write the frame as CSV."""
    log.info(f"Writing to CSV file '{filepath}'")
    # the same rendering `to_csv` gives, so a file and a response hold the same thing
    result._flatten().write_csv(filepath)  # noqa: SLF001


def _write_xlsx(result: ExportMixin, filepath: str) -> None:
    """Write the frame as a spreadsheet."""
    log.info(f"Writing to spreadsheet file '{filepath}'")
    # polars writes through XlsxWriter and names it in its own error
    import_optional("xlsxwriter", "Writing a spreadsheet", extra="excel")
    result._flatten().write_excel(filepath)  # noqa: SLF001


def _write_json(result: ExportMixin, filepath: str) -> None:
    """Write the frame as JSON."""
    # JSON has arrays of its own, so a list of station ids stays a list. The records
    # are the frame's, not the `{"metadata": ..., "values": [...]}` envelope `to_json`
    # returns -- a file holds the data, and the envelope describes a response
    log.info(f"Writing to JSON file '{filepath}'")
    result._iso_datetimes().write_json(filepath)  # noqa: SLF001


def _write_jsonl(result: ExportMixin, filepath: str) -> None:
    """Write the frame as JSON Lines, which is NDJSON under either extension."""
    # one JSON object per line, which is what a stream of records is read as: what `to_ndjson` returns
    log.info(f"Writing to JSON Lines file '{filepath}'")
    result._iso_datetimes().write_ndjson(filepath)  # noqa: SLF001


def _write_geojson(result: ExportMixin, filepath: str) -> None:
    """Write the frame as GeoJSON: the feature collection, written as `to_geojson` writes it."""
    # a `.geojson` file is read by tools that expect a `FeatureCollection` at the top, which is what
    # `to_ogc_feature_collection` returns (GH-4891); a `.json` file holds the records and not the envelope
    log.info(f"Writing to GeoJSON file '{filepath}'")
    collection = result.to_ogc_feature_collection()
    # bytes, as `ensure_ascii=False` writes UTF-8 and a text file would translate the newlines on Windows
    Path(filepath).write_bytes(dumps_json(collection, indent=4, ensure_ascii=False).encode("utf-8"))


def _write_feather(result: ExportMixin, filepath: str) -> None:
    """Write the frame as Feather."""
    # https://arrow.apache.org/docs/python/feather.html
    log.info(f"Writing to Feather file '{filepath}'")
    result.df.write_ipc(filepath, compression="lz4")


def _write_parquet(result: ExportMixin, filepath: str, *, attributes: Mapping[str, str] | None = None) -> None:
    """Write the frame as Parquet, with the licence, the credit line and the date in its key-value metadata."""
    """
    # Acquire data and store to Parquet file.
    alias fetch="wetterdienst values --provider=dwd --network=observation --stations=1048,4411 --parameters=daily/kl --periods=recent"
    fetch --target="file://observations.parquet"

    # Check Parquet file.
    parquet-tools schema observations.parquet
    parquet-tools head observations.parquet

    # References
    - https://arrow.apache.org/docs/python/parquet.html
    """  # noqa:E501

    log.info(f"Writing to Parquet file '{filepath}'")

    result.df.write_parquet(filepath, metadata=dict(attributes or {}) or None)


def _write_zarr(result: ExportMixin, filepath: str, *, attributes: Mapping[str, str] | None = None) -> None:
    """Write the frame to a Zarr group."""
    _write_array_store(result, filepath, netcdf=False, attributes=attributes)


def _write_netcdf(result: ExportMixin, filepath: str, *, attributes: Mapping[str, str] | None = None) -> None:
    """Write the frame to a NetCDF file."""
    """
    # Acquire data and store to Zarr group or NetCDF file.
    alias fetch="wetterdienst dwd observation values --stations=1048,4411 --parameters=daily/kl --periods=recent"
    fetch --target="file://observation.zarr"
    fetch --target="file://observation.nc"

    # References
    - https://xarray.pydata.org/en/stable/generated/xarray.Dataset.from_dataframe.html
    - https://xarray.pydata.org/en/stable/generated/xarray.Dataset.to_zarr.html
    - https://xarray.pydata.org/en/stable/generated/xarray.Dataset.to_netcdf.html
    """

    _write_array_store(result, filepath, netcdf=True, attributes=attributes)


#: the file writers, by the extension the decoded path of a `file://` target ends in, read in any case (`.CSV`)
FILE_WRITERS: dict[str, FileWriter] = {
    ".csv": _write_csv,
    ".xlsx": _write_xlsx,
    ".json": _write_json,
    ".jsonl": _write_jsonl,
    ".ndjson": _write_jsonl,
    ".geojson": _write_geojson,
    ".feather": _write_feather,
    ".parquet": _write_parquet,
    ".zarr": _write_zarr,
    ".nc": _write_netcdf,
}


#: the file types that hold the licence, the credit line and the date of the data themselves, in Parquet's key-value
#: metadata and in the attributes of a NetCDF file and a Zarr group, so that they are written with it by default. The
#: others are bare, and `with_metadata` writes the block beside them
SELF_DESCRIBING = frozenset({".parquet", ".zarr", ".nc"})


def _write_with_metadata(
    writer: FileWriter,
    extension: str,
    result: ExportMixin | DwdWeatherAlertResult | DwdStormCellsResult,
    filepath: str,
    *,
    with_metadata: bool,
) -> None:
    """Write the file, with the metadata block in it or beside it as the type and `with_metadata` say."""
    # built before anything is written: a result with nothing to describe is refused with no file left behind
    if with_metadata:
        block = require_block(result, heavy=True, beside=filepath)
    elif extension in SELF_DESCRIBING:
        block = metadata_block(result, heavy=False)
        # no block for a request class the registry does not name: the list of the files read would be dropped
        if block is None and getattr(result, "sources", None) is not None:
            msg = (
                f"Invalid `with_sources`: {type(result).__name__} has no provider to describe, so '{filepath}' has "
                "no place for the list; leave with_sources out."
            )
            raise ExportRefusedError(msg)
    else:
        block = None
    if extension in SELF_DESCRIBING:
        writer(result, filepath, attributes=None if block is None else block_attributes(block))
        return
    writer(result, filepath)
    if block is not None:
        log.info(f"Writing the metadata beside '{filepath}'")
        write_sidecar(block, filepath)


def _write_file(
    result: ExportMixin | DwdWeatherAlertResult | DwdStormCellsResult,
    target: str,
    connspec: ConnectionString,
    if_exists: IfExists,
    *,
    with_metadata: bool = False,
    writers: Mapping[str, FileWriter] = FILE_WRITERS,
) -> None:
    """Write the frame to the file a `file://` target names, by its extension.

    `writers` are the file types of the result: those of `FILE_WRITERS` for a frame, those of `ALERT_FILE_FORMATS`
    for the alerts result, whose refusal of an unknown extension then lists them.

    A self-describing file carries the metadata block of the REST API, light by default and with its units and quality
    legend under `with_metadata`. Any other file is bare unless `with_metadata` asks for `<file>.metadata.json` beside
    it, which holds the same block with those heavy parts. Nothing is written for a file that is skipped, and
    `with_metadata` for a result with no provider to describe is refused before the file is written, for any type.
    A sidecar of an earlier write is overwritten by the next `with_metadata` write and left as it is by one without.
    """
    refuse_unknown_if_exists(if_exists)
    filepath = connspec.path
    if writers is FILE_WRITERS:
        # the alerts and the storm cells say a directory that is not there themselves (`Could not write --target`)
        refuse_missing_directory(connspec)
    if writers is not FILE_WRITERS:
        # a file type the result is not written as is refused first, whatever the file is there or `append` is asked:
        # `skip` would else return in silence for a `.parquet` that exists, and `fail` call it "already exists"
        _find_writer(target, filepath, writers)

    if if_exists == "append":
        msg = "Append mode is not supported for file exports."
        raise ExportRefusedError(msg)

    if Path(filepath).exists():
        if if_exists == "fail":
            msg = f"File '{filepath}' already exists, aborting write due to if_exists='fail'."
            raise TargetExistsError(msg)
        if if_exists == "skip":
            log.warning(f"File '{filepath}' exists: nothing was written (if_exists='skip').")
            return

    extension, writer = _find_writer(target, filepath, writers)
    _write_with_metadata(writer, extension, result, filepath, with_metadata=with_metadata)


def _find_writer(target: str, filepath: str, writers: Mapping[str, FileWriter]) -> tuple[str, FileWriter]:
    """Find the writer of the file type the path ends in, or refuse the target as one nothing here writes.

    Raises:
        ExportRefusedError: The path ends in none of the extensions of `writers`.

    """
    for extension, writer in writers.items():
        if filepath.lower().endswith(extension):
            return extension, writer
    msg = f"Unknown export file type for target '{target}'"
    if writers is not FILE_WRITERS:
        msg += f": this result is written as {', '.join(sorted(writers))}"
    # the target as written, where a `?` that is a query is not the `%3F` of a file name, which the path has decoded
    raw = target.removeprefix("file://").lower()
    if any(raw[:i].endswith(tuple(writers)) for i, char in enumerate(raw) if char == "?"):
        # everything after `file://` is the path, so a `?a=1` after a known extension belongs to the file name, which
        # then has no extension: that is a query string, where `what?.png` is an unknown type with a `?` in its name
        msg += ". A file target has no query string: write a '?' of the file name as %3F, and leave a query out"
    raise ExportRefusedError(msg)


def _connect_duckdb(duckdb: ModuleType, database: str) -> DuckDBPyConnection:
    """Open the database for writing, a new file in the storage format of DuckDB 1.0 where DuckDB is 2 or newer.

    DuckDB 2 writes a format by default that DuckDB 1.x cannot open, so a new file is created as `v1.0.0`, which DuckDB
    1.5 wrote as well and which 1.5 and 2 read: a reader on 1.5 keeps working. DuckDB 1.5 writes it anyway, and is
    opened as it was. A file that exists keeps its own format whatever is asked, and is opened as before, so that a
    caller who connects to it meanwhile is not refused: DuckDB refuses a connection to a file in this process that has
    another configuration than one already open. Each way is tried in turn, a new file with the setting first, a file
    that exists without it first, so that a connection of a caller or of another export that holds the file open does
    not fail the write.
    """
    plain = {}
    pinned = {"storage_compatibility_version": "v1.0.0"}
    major = re.match(r"\s*v?(\d+)", str(duckdb.__version__))
    if major is None or int(major.group(1)) < 2:
        return duckdb.connect(database=database, read_only=False)
    configs = [plain, pinned] if Path(database).exists() else [pinned, plain]
    try:
        return duckdb.connect(database=database, read_only=False, config=configs[0])
    except duckdb.ConnectionException:
        return duckdb.connect(database=database, read_only=False, config=configs[1])


#: held from the connection to its close, so that two exports of this process never share a DuckDB instance
_duckdb_lock = threading.Lock()


@contextmanager
def _duckdb_connection(duckdb: ModuleType, database: str) -> Generator[DuckDBPyConnection]:
    """Open the database for writing and close it, one export of this process at a time.

    Connections to one file in one process share a DuckDB instance. On DuckDB 2 a thread can get that instance before
    the first connection has registered the functions that read a frame: "Table Function with name python_arrow_scan
    does not exist!" (GH-4457). A connection of the caller's own, and other processes, are not held back.
    """
    with _duckdb_lock:
        connection = _connect_duckdb(duckdb, database)
        try:
            yield connection
        finally:
            connection.close()


def _quote_identifier(name: str) -> str:
    """Write a name as an identifier of DuckDB's SQL: in double quotes, a double quote in it doubled (GH-4856).

    The table is the caller's own word (`?table=`), and unquoted it was SQL: `my-table`, `select`, `we ather` and `1abc`
    failed with a parser error where SQLite takes them, and what came after a `;` ran as a statement of its own.
    """
    return '"' + name.replace('"', '""') + '"'


def _ascii_lower(text: str) -> str:
    """Lowercase A to Z only, as the catalog of DuckDB does: `Ä` and `ä` are two tables, `Weather` and `weather` one."""
    return text.translate(str.maketrans(string.ascii_uppercase, string.ascii_lowercase))


def _duckdb_table_exists(connection: DuckDBPyConnection, name: str) -> bool:
    """Say whether the database of the connection holds a table (or a view) of this name in its current schema.

    The name is compared here and is no part of the query, and in the way DuckDB finds a table: without regard to the
    case of A to Z (a table created as `Weather` is found by `weather`, and `CREATE TABLE weather` then fails; SQL's
    `lower()` would say `Ä` is `ä`, which the catalog does not). The schema is the current one:
    `information_schema.tables` holds the system's own `tables` and `columns` as well, which `table=tables` is not.
    Read to its end (`fetchall`): DuckDB 2 runs no other query on the connection before.
    """
    rows = connection.execute(
        "SELECT table_name FROM information_schema.tables "
        "WHERE table_schema = current_schema() AND table_catalog = current_database();"
    ).fetchall()
    wanted = _ascii_lower(name)
    return any(_ascii_lower(row[0]) == wanted for row in rows)


def _redact_path(path: str) -> str:
    """Hide the secrets of a query in a decoded database path, such as `md:dwd?motherduck_token=...`."""
    return redact_password(f"duckdb://{path}").removeprefix("duckdb://")


def _write_duckdb(result: ExportMixin, target: str, connspec: ConnectionString, if_exists: IfExists) -> None:  # noqa: ARG001
    """Write the frame to a DuckDB database."""
    database = connspec.database
    tablename = connspec.table
    """
    ====================
    DuckDB database sink
    ====================

    Install Python driver::

        pip install duckdb

    Acquire data::

        wetterdienst dwd observation values --stations=1048,4411 --parameters=daily/kl --periods=recent --target="duckdb:///dwd.duckdb?table=weather"

    Example queries::

        python -c 'import duckdb; c = duckdb.connect(database="dwd.duckdb"); print(c.table("weather"))'
        python -c 'import duckdb; c = duckdb.connect(database="dwd.duckdb"); print(c.execute("SELECT * FROM weather").df())'

    """  # noqa:E501
    log.info(f"Writing to DuckDB. database={_redact_path(database)}, table={tablename}")
    duckdb = import_optional("duckdb", "Writing to DuckDB", extra="duckdb")

    df = copy(result.df)

    df = df.with_columns(cs.datetime().dt.replace_time_zone(None))
    # a column with no value is polars' `Null`, which DuckDB 2 makes a column of the type "NULL" in a new table, and
    # a later append of values into it fails; as text it takes any value later, as the INTEGER of DuckDB 1.x did
    df = df.with_columns(pl.col(name).cast(pl.String) for name, dtype in df.schema.items() if dtype == pl.Null)

    # a name of its own, which no table of the caller's can be called: `table=origin` was the frame it reads
    frame = "__wetterdienst_frame"
    table = _quote_identifier(tablename)
    with _duckdb_connection(duckdb, database) as connection:
        connection.register(frame, df)
        select = f"SELECT * FROM {_quote_identifier(frame)}"  # noqa: S608
        if if_exists == "replace":
            connection.execute(f"DROP TABLE IF EXISTS {table};")
            connection.execute(f"CREATE TABLE {table} AS {select};")
        elif if_exists == "append":
            if not _duckdb_table_exists(connection, tablename):
                connection.execute(f"CREATE TABLE {table} AS {select};")
            else:
                # `BY NAME`, because a plain `INSERT ... SELECT *` matches by position: two runs
                # whose frames carry the same number of columns under different names were
                # accepted, and the second one's values landed under the first one's headings.
                # A `--shape=wide` schedule does that by changing one parameter -- a day's
                # precipitation was filed as its temperature, exit 0 and nothing said. Matching
                # by name refuses that with `Binder Error: Table "weather" does not have a
                # column with name "precipitation_amount"`, and still accepts a frame whose
                # columns are a subset, filling the rest with nulls
                connection.execute(f"INSERT INTO {table} BY NAME {select};")
        elif if_exists == "fail":
            # Will fail if table exists. Asked, and not read off a `CatalogException` of the `CREATE`: `skip` of
            # `TimeseriesValues.to_target` takes this for "the table is there", which no other catalog error is
            if _duckdb_table_exists(connection, tablename):
                msg = f"Table '{tablename}' already exists in the database, aborting write due to if_exists='fail'."
                raise TargetExistsError(msg)
            connection.execute(f"CREATE TABLE {table} AS {select};")
        elif if_exists == "skip":
            # Only create if not exists, skip if exists
            if not _duckdb_table_exists(connection, tablename):
                connection.execute(f"CREATE TABLE {table} AS {select};")
            else:
                log.warning(f"Table {tablename} exists: nothing was written (if_exists='skip').")
    log.info("Writing to DuckDB finished")


def _write_influxdb(result: ExportMixin, target: str, connspec: ConnectionString, if_exists: IfExists) -> None:  # noqa: ARG001
    """Write the frame to InfluxDB, of the version the protocol names.

    ==========================
    InfluxDB 1.x database sink
    ==========================

    Install Python driver::

        pip install influxdb

    Run database::

        docker run -it --rm --publish=8086:8086 influxdb:1.8

    Acquire data::

        alias fetch="wetterdienst values --provider=dwd --network=observation --parameters=daily/kl --periods=recent --stations=1048,4411"
        fetch --target="influxdb://localhost/?database=dwd&table=weather"

    Example queries::

        http 'localhost:8086/query?db=dwd&q=SELECT * FROM weather;'
        http 'localhost:8086/query?db=dwd&q=SELECT COUNT(*) FROM weather;'


    ==========================
    InfluxDB 2.x database sink
    ==========================

    Install Python driver::

        pip install influxdb_client

    Run database::

        docker run -it --rm --publish=8086:8086 influxdb:2.0
        influx setup --name=default --username=root --password=12345678 --org=acme --bucket=dwd --retention=0 --force

    Acquire data::

        INFLUXDB_ORGANIZATION=acme
        INFLUXDB_TOKEN=t5PJry6TyepGsG7IY_n0K4VHp5uPvt9iap60qNHIXL4E6mW9dLmowGdNz0BDi6aK_bAbtD76Z7ddfho6luL2LA==
        # percent-encode a `%` or `@` in the token, and a `%`, `@`, `:` or `/` in the
        # organization (`%25`, `%40`, `%3A`, `%2F`)

        alias fetch="wetterdienst values --provider=dwd --network=observation --parameters=daily/kl --periods=recent --stations=1048,4411"
        fetch --target="influxdb2://${INFLUXDB_ORGANIZATION}:${INFLUXDB_TOKEN}@localhost/?database=dwd&table=weather"

    Example queries::

        influx query 'from(bucket:"dwd") |> range(start:-2d) |> limit(n: 10)'


    ==========================
    InfluxDB 3.x database sink
    ==========================

    Install Python driver::

        pip install influxdb3_python

    Acquire data::

        INFLUXDB_ORGANIZATION=acme
        INFLUXDB_TOKEN=t5PJry6TyepGsG7IY_n0K4VHp5uPvt9iap60qNHIXL4E6mW9dLmowGdNz0BDi6aK_bAbtD76Z7ddfho6luL2LA==
        # percent-encode a `%` or `@` in the token, and a `%`, `@`, `:` or `/` in the
        # organization (`%25`, `%40`, `%3A`, `%2F`)
        INFLUXDB_HOST="eu-central-1-1.aws.cloud2.influxdata.com"

        alias fetch="wetterdienst values --provider=dwd --network=observation --parameters=daily/kl --periods=recent --stations=1048,4411"
        fetch --target="influxdb3s://${INFLUXDB_ORGANIZATION}:${INFLUXDB_TOKEN}@${INFLUXDB_HOST}/?database=dwd&table=weather"

    Example queries::

        influx query 'from(bucket:"dwd") |> range(start:-2d) |> limit(n: 10)'
    """  # noqa:E501
    _refuse_influxdb_mode(if_exists)
    version = _influxdb_version(connspec.protocol)
    _refuse_frame_without_points(result.df)

    # read once: each access of `table` parses the query of the target, too much to do for every point
    tablename = connspec.table
    log.info(f"Writing to InfluxDB version {version}. database={connspec.database}, table={tablename}")

    # Set up the connection: the class of a point (InfluxDB 1 takes a dict instead) and how the points are written,
    # each where its client is made
    connect = {1: _connect_influxdb1, 2: _connect_influxdb2, 3: _connect_influxdb3}[version]
    point_class, write = connect(connspec)

    points = []
    for record in result.df.iter_rows(named=True):
        time = record.pop("timestamp").isoformat()
        tags = {
            "station_id": record.pop("station_id"),
            "resolution": record.pop("resolution"),
            "dataset": record.pop("dataset"),
        }
        parameter = record.pop("parameter", None)
        # the flags of a long row go beside its value and never alone; a wide row names each flags column
        # after its parameter, and those are fields like the values
        quality_flags = record.pop("quality_flags", None)
        fields = _influxdb_fields(record)
        if not fields:
            continue
        # long format: the parameter is a tag, and the flags go beside the value
        if parameter:
            tags["parameter"] = parameter
            if quality_flags:
                fields["quality_flags"] = quality_flags
        if point_class is None:
            point = {"measurement": tablename, "time": time, "tags": tags, "fields": fields}
        else:
            point = _influxdb_point(point_class, tablename, time, tags, fields)
        points.append(point)

    # Write to InfluxDB.
    write(points)

    log.info("Writing to InfluxDB finished")


def _refuse_influxdb_mode(if_exists: IfExists) -> None:
    """Refuse the `if_exists` that asks whether the measurement exists, which this sink never does."""
    # every write here is points, and a point carrying the timestamp and tags another
    # already has replaces that one, so what this sink does is exactly `append`. Refusing
    # that spelling made the batch export impossible: `TimeseriesValues.to_target` writes
    # its first station with the `if_exists` it was given and every station after it with
    # `append`, so no argument let a multi-station request reach InfluxDB at all.
    #
    # `replace` is accepted for the same reason it always was -- it is the default, and a
    # caller who has not thought about the question should not be stopped -- but it does
    # not delete what is already in the measurement, because nothing here issues a delete.
    # `fail` and `skip` are refused rather than quietly meaning `append`: both turn on
    # whether the measurement already exists, and this sink never asks
    if if_exists in ("fail", "skip"):
        msg = (
            f"if_exists='{if_exists}' is not supported for InfluxDB exports, which would "
            f"have to ask whether the measurement exists; use 'append' or 'replace'."
        )
        raise ExportRefusedError(msg)


def _influxdb_version(protocol: str) -> int:
    """Give the InfluxDB version the protocol of a target names."""
    if protocol in ["influxdb", "influxdbs", "influxdb1", "influxdb1s"]:
        return 1
    if protocol in ["influxdb2", "influxdb2s"]:
        return 2
    if protocol in ["influxdb3", "influxdb3s"]:
        return 3
    msg = f"Unknown protocol variant '{protocol}' for InfluxDB"
    raise ExportRefusedError(msg)


def _refuse_frame_without_points(df: pl.DataFrame) -> None:
    """Refuse a frame that has not what a point is made of."""
    # a point is a reading at a time of a station, resolution and dataset: a frame without these, such as the stations
    # (`start_timestamp` and `end_timestamp`, no `timestamp`), has nothing to write, and failed with a bare `KeyError`
    # on the first row after the client had connected
    missing = [name for name in ("timestamp", "station_id", "resolution", "dataset") if name not in df.columns]
    if missing:
        msg = (
            f"InfluxDB stores readings at a time, and this frame has no {', '.join(f'`{name}`' for name in missing)} "
            f"column to make a point of; write it to a file or another database instead (duckdb://, sqlite://, ...)."
        )
        raise ExportRefusedError(msg)


def _influxdb_address(connspec: ConnectionString) -> tuple[str, str | None]:
    """Give the scheme and the host of a target as the clients take them."""
    # the InfluxDB 2 and 3 clients take the server as one URL: https for the `s` variants,
    # the target's port, and an IPv6 host in the brackets `ConnectionString` reads it out of.
    # The InfluxDB 1 client formats its host into its base URL as given, so it gets them too;
    # it reads the host nowhere else but for UDP, which this sink does not use
    scheme = "https" if connspec.protocol.endswith("s") else "http"
    netloc = f"[{connspec.host}]" if ":" in (connspec.host or "") else connspec.host
    return scheme, netloc


def _connect_influxdb1(connspec: ConnectionString) -> tuple[Any, Callable[[list[Any]], None]]:
    """Make the client of InfluxDB 1 and its database, and give how points are written; a point of it is a dict."""
    _, netloc = _influxdb_address(connspec)
    influxdb = import_optional("influxdb", "Writing to InfluxDB 1", extra="influxdb")

    client_v1 = influxdb.InfluxDBClient(
        host=netloc,
        port=connspec.port or 8086,
        username=connspec.username,
        password=connspec.password,
        database=connspec.database,
        ssl=connspec.protocol.endswith("s"),
        # the client's own default is not to check the server's certificate, which left the
        # `s` of the scheme promising a TLS that anyone on the path could stand in for. True
        # is what `requests` reads `REQUESTS_CA_BUNDLE` for, so a certificate of one's own
        # is trusted by naming its CA there, not by switching the check off (GH-3342)
        verify_ssl=True,
    )
    client_v1.create_database(connspec.database)

    def write(points: list[Any]) -> None:
        client_v1.write_points(
            points=points,
            batch_size=50000,
        )

    return None, write


def _connect_influxdb2(connspec: ConnectionString) -> tuple[Any, Callable[[list[Any]], None]]:
    """Make the client of InfluxDB 2, and give the class of its points and how they are written."""
    scheme, netloc = _influxdb_address(connspec)
    influxdb_client = import_optional("influxdb_client", "Writing to InfluxDB 2", extra="influxdb")
    write_api_module = import_optional("influxdb_client.client.write_api", "Writing to InfluxDB 2", extra="influxdb")

    url = f"{scheme}://{netloc}:{connspec.port or 8086}"
    client_v2 = influxdb_client.InfluxDBClient(url=url, org=connspec.username or "", token=connspec.password or "")
    write_api = client_v2.write_api(write_options=write_api_module.SYNCHRONOUS)

    def write(points: list[Any]) -> None:
        write_api.write(bucket=connspec.database, record=points)
        write_api.close()

    return influxdb_client.Point, write


def _connect_influxdb3(connspec: ConnectionString) -> tuple[Any, Callable[[list[Any]], None]]:
    """Make the client of InfluxDB 3, and give the class of its points and how they are written."""
    scheme, netloc = _influxdb_address(connspec)
    influxdb_client_3 = import_optional("influxdb_client_3", "Writing to InfluxDB 3", extra="influxdb")
    write_api_module = import_optional(
        "influxdb_client_3.write_client.client.write_api", "Writing to InfluxDB 3", extra="influxdb"
    )

    write_options = influxdb_client_3.WriteOptions(write_type=write_api_module.WriteType.synchronous)
    wco = influxdb_client_3.write_client_options(WriteOptions=write_options)
    # with no port, 443 for https, as the client defaults to whatever the scheme, and
    # for http the 8181 an InfluxDB 3 Core listens on. No host is left to the client,
    # which refuses it by name
    port = connspec.port or (443 if scheme == "https" else 8181)
    client_v3 = influxdb_client_3.InfluxDBClient3(
        host=connspec.host and f"{scheme}://{netloc}:{port}",
        org=connspec.username,
        token=connspec.password,
        write_client_options=wco,
        database=connspec.database,
    )

    def write(points: list[Any]) -> None:
        client_v3.write(record=points)

    return influxdb_client_3.Point, write


def _influxdb_fields(record: dict[str, Any]) -> dict[str, Any]:
    """Give the fields of a point of what is left of a row: a single value (long format) or several (wide)."""
    fields = {k: v for k, v in record.items() if v is not None}
    # in a wide row the flags `raw:` gives a value mapped from a sentinel are not written without the value
    # (GH-2759). Any other flag of a missing value is written as before
    return {
        k: v
        for k, v in fields.items()
        if not (
            k.endswith("_quality_flags") and "raw:" in str(v) and record.get(k.removesuffix("_quality_flags")) is None
        )
    }


def _influxdb_point(
    point_class: Any,  # noqa: ANN401
    tablename: str | None,
    time: str,
    tags: dict[str, str],
    fields: dict[str, Any],
) -> Any:  # noqa: ANN401
    """Make a point of InfluxDB 2 or 3 of what a dict of InfluxDB 1 holds."""
    point = point_class(tablename).time(time)
    for tag, value in tags.items():
        point = point.tag(tag, value)
    for field, value in fields.items():
        point = point.field(field, value)
    return point


def _write_cratedb(result: ExportMixin, target: str, connspec: ConnectionString, if_exists: IfExists) -> None:
    """Write the frame to CrateDB."""
    database = connspec.database
    tablename = connspec.table
    """
    =====================
    CrateDB database sink
    =====================

    Install Python driver::

        pip install "wetterdienst[cratedb]" crash

    Run database::

        docker run -it --rm --publish=4200:4200 --env CRATE_HEAP_SIZE=2048M crate/crate:nightly

    Acquire data::

        wetterdienst values --provider=dwd --network=observation --parameters=daily/kl --periods=recent --stations=1048,4411 --target="crate://crate@localhost/dwd?table=weather"

    Example queries::

        psql postgres://crate@localhost --command 'SELECT * FROM dwd.weather;'

        crash -c 'select * from dwd.weather;'
        crash -c 'select count(*) from dwd.weather;'
        crash -c "select *, date_format('%Y-%m-%dT%H:%i:%s.%fZ', timestamp) as datetime from dwd.weather order by datetime limit 10;"

    """  # noqa:E501
    log.info(f"Writing to CrateDB. target={redact_password(target)}, table={tablename}")

    # the dialect first: it is what `to_sql` loads by the name `crate`, and SQLAlchemy alone
    # does not carry it, so without it the `export` extra is no help
    import_optional("sqlalchemy_cratedb", "Writing to CrateDB", extra="cratedb")
    sqlalchemy = import_optional("sqlalchemy", "Writing to CrateDB", extra="export")

    # CrateDB's SQLAlchemy driver doesn't accept `database` or `table` query parameters.
    # Rebuilt from the reading above, with the password encoded again, so SQLAlchemy reads
    # it back as the same password whatever it holds
    cratedb_target = sqlalchemy.engine.URL.create(
        "crate",
        username=connspec.username,
        password=connspec.password,
        host=connspec.host,
        port=connspec.port,
    ).render_as_string(hide_password=False)

    # Convert timezone-aware datetime fields to naive ones.
    # The CrateDB driver does not write timezone-qualified timestamps, so the instants are written as UTC without one.
    # Cast an Enum or a Categorical column, which a caller may have made of the frame's own, to String so
    # the pandas/SQLAlchemy write gets plain text, not a pandas Categorical (GH-3694).
    df = result.df.with_columns(
        cs.datetime().dt.replace_time_zone(time_zone=None),
        pl.col(pl.Enum, pl.Categorical).cast(pl.String),
    )
    if if_exists in ("skip", "fail"):
        engine = sqlalchemy.create_engine(cratedb_target)
        insp = sqlalchemy.inspect(engine)
        if insp.has_table(tablename, schema=database):
            if if_exists == "skip":
                log.warning(f"Table {tablename} exists: nothing was written (if_exists='skip').")
                return
            # asked ourselves rather than letting pandas raise its own `ValueError`, so that
            # a refusal is one class wherever it comes from
            msg = f"Table '{tablename}' already exists in the database, aborting write due to if_exists='fail'."
            raise TargetExistsError(msg)
    df.to_pandas().to_sql(
        name=tablename,
        con=cratedb_target,
        schema=database,
        if_exists=if_exists if if_exists != "skip" else "fail",
        index=False,
        chunksize=5000,
    )
    log.info("Writing to CrateDB finished")


def _write_sqlalchemy(result: ExportMixin, target: str, connspec: ConnectionString, if_exists: IfExists) -> None:  # noqa: C901
    """Write the frame to any database SQLAlchemy has a dialect for."""
    tablename = connspec.table
    """
    ================================
    Generic SQLAlchemy database sink
    ================================

    Install Python driver::

        pip install sqlalchemy

    Examples::

        # Prepare
        alias fetch='wetterdienst values --provider=dwd --network=observation --parameters=daily/kl
            --periods=recent --stations=1048,4411'

        # Acquire data.
        fetch --target="sqlite:///dwd.sqlite?table=weather"

        # Query data.
        sqlite3 dwd.sqlite "SELECT * FROM weather;"

    """
    chunk_size = 5000

    log.info("Writing to SQL database")
    sqlalchemy = import_optional("sqlalchemy", "Writing to a SQL database", extra="export")
    from sqlalchemy.dialects.mssql.base import DATETIME2, NVARCHAR, MSDialect  # noqa: PLC0415
    from sqlalchemy.dialects.mysql.base import MySQLDialect  # noqa: PLC0415

    # `table` is ours, read above to name the table; SQLAlchemy hands every query argument
    # to the driver as a connection option, and psycopg, psycopg2, mysqlclient and pymysql
    # refuse one they do not know, so a `postgresql://` or `mysql://` target could not
    # connect at all. Only `table` goes: the rest of the query (`sslmode`, `charset`, ...)
    # is the driver's
    # SQLAlchemy's own reading, which `ConnectionString` copies; read here by SQLAlchemy
    # itself because 2.0 leaves the database as written and 2.1 decodes it
    url = sqlalchemy.make_url(target).difference_update_query(["table"])
    # the protocols this sink writes are the dialects SQLAlchemy has, so it is asked, and
    # before an engine is made: an unknown one would come out of `create_engine` as
    # SQLAlchemy's `NoSuchModuleError`, a failure of ours to the CLI and a traceback to a caller
    try:
        url.get_dialect()
    except sqlalchemy.exc.NoSuchModuleError as e:
        msg = (
            f"Unknown export protocol '{url.drivername}': nothing here writes it. Supported are "
            f"file://, duckdb://, influxdb://, crate:// and the SQLAlchemy dialects that are installed, "
            f"such as sqlite://, postgresql:// and mysql://."
        )
        raise ExportRefusedError(msg) from e
    if url.get_backend_name() == "sqlite":
        # Honour SQLite's SQLITE_MAX_VARIABLE_NUMBER, which defaults to 999 for SQLite
        # versions prior to 3.32.0 (2020-05-22) and to 32766 from then on, see
        # https://www.sqlite.org/limits.html#max_variable_number. A multi-row insert
        # carries one variable per cell, so the rows per insert follow from the columns.
        # Decided on the parsed URL, not the string: `sqlite+pysqlite://` and
        # `sqlite+pysqlcipher://` name their driver and are SQLite all the same
        import sqlite3  # noqa: PLC0415

        max_variables = 999 if sqlite3.sqlite_version_info < (3, 32, 0) else 32766
        chunk_size = min(chunk_size, max_variables // len(result.df.columns))
    if url.get_backend_name() == "postgresql":
        # a bare `postgresql://` means psycopg2 to SQLAlchemy 2.0 and psycopg 3 to 2.1,
        # which needs Python 3.11, so both are allowed. The `postgresql` extra installs
        # psycopg 3: named here, the same URL finds it on either. A target naming its
        # driver keeps it, and without psycopg 3 SQLAlchemy picks as it always did
        if url.drivername == "postgresql" and _psycopg_imports():
            url = url.set(drivername="postgresql+psycopg")
        # psycopg 3 and pg8000 bind on the server, which takes at most 65535 parameters a
        # statement, and a multi-row insert carries one per cell. psycopg2 binds on the
        # client and needs no cap, but smaller inserts cost it nothing but round trips
        chunk_size = min(chunk_size, 65535 // len(result.df.columns))
    try:
        engine = sqlalchemy.create_engine(url)
    except ModuleNotFoundError as e:
        # the driver behind the URL (`MySQLdb`, `psycopg2`) is imported here, by SQLAlchemy
        missing = _driver_missing(e, url)
        if missing is None:
            raise
        raise missing from e
    try:
        if if_exists in ("skip", "fail") and sqlalchemy.inspect(engine).has_table(tablename):
            if if_exists == "skip":
                log.warning(f"Table {tablename} exists: nothing was written (if_exists='skip').")
                return
            # asked ourselves rather than letting pandas raise its own `ValueError`, so that
            # a refusal is one class wherever it comes from
            msg = f"Table '{tablename}' already exists in the database, aborting write due to if_exists='fail'."
            raise TargetExistsError(msg)
        # an Enum or a Categorical column, which a caller may have made of the frame's own, as plain text:
        # pandas would hand the dialect a Categorical (GH-3694)
        columns = [pl.col(pl.Enum, pl.Categorical).cast(pl.String)]
        # `to_sql` takes SQLAlchemy types here, which pandas' annotation leaves out
        dtype: dict[Any, Any] | None = None
        if isinstance(engine.dialect, (MySQLDialect, MSDialect)):
            # pandas writes a zoned datetime as `TIMESTAMP(timezone=True)`, which MySQL,
            # MariaDB and the dialects built on theirs compile to a plain `TIMESTAMP`:
            # nothing before 1970, and converted from the session's time zone, so a
            # pre-1970 row is refused or stored as zeros. A naive one becomes `DATETIME`
            # (years 1000 to 9999), so every datetime column goes in as naive UTC.
            # SQL Server compiles it to `TIMESTAMP` too, which there is `rowversion`, a
            # row counter that takes no value at all
            columns.append(cs.datetime().dt.convert_time_zone("UTC").dt.replace_time_zone(None))
        frame = result.df.with_columns(columns)
        if isinstance(engine.dialect, MSDialect):
            # SQL Server takes at most 2100 parameters a request, 2099 here to leave room
            # for a driver that counts one more, and 1000 rows in a table value constructor
            chunk_size = min(chunk_size, 1000, 2099 // len(result.df.columns))
            # a naive datetime would be SQL Server's `DATETIME`, which starts in 1753 and
            # rounds to 1/300 s; `DATETIME2` holds every year a Python datetime can
            dtype = {name: DATETIME2() for name in frame.select(cs.datetime()).columns}
            # pandas declares text as `Text`, which is `VARCHAR(max)` here (`TEXT` before
            # SQL Server 2012): stored in the column's code page, so under a collation
            # such as `SQL_Latin1_General_CP1_CI_AS` (Windows-1252, the default of an
            # English install) a name like `Łódź` or `Třeboň` loses every character
            # outside it to a `?`.
            # `NVARCHAR(max)` holds Unicode. Read off the frame after the Enum and Categorical cast, and
            # with a column of nothing but nulls, which pandas also declares as `Text`
            dtype |= {
                name: NVARCHAR()
                for name in frame.select(cs.string(include_categorical=True), cs.by_dtype(pl.Null)).columns
            }
        frame.to_pandas().to_sql(
            name=tablename,
            con=engine,
            if_exists=if_exists if if_exists != "skip" else "fail",
            index=False,
            method="multi",
            chunksize=chunk_size,
            dtype=dtype,
        )
    finally:
        engine.dispose()
    log.info("Writing to SQL database finished")


#: the sinks, by the scheme of the target: `file://`, `duckdb://` and `crate://` as written, and every variant of
#: `influxdb` (`influxdb2s://`) by the protocol, which is lower-cased. Any other target goes to `_write_sqlalchemy`
SINKS: dict[str, Sink] = {
    "file": _write_file,
    "duckdb": _write_duckdb,
    "influxdb": _write_influxdb,
    "crate": _write_cratedb,
}


def refuse_missing_directory(connspec: ConnectionString) -> None:
    """Refuse a target whose file is to be made in a directory that is not there, in one line (GH-4860).

    A file (`file://`), a DuckDB file and a SQLite file are made in the directory they name, which none of them makes:
    a `FileNotFoundError` came out of the writer with thirty lines of frames. It depends on the target alone, so the
    command line asks it before anything is downloaded. A Zarr store makes its own parents, and a `~` is the home
    directory to the writers, as it is here. A directory that cannot be looked at (no right to, a name too long) is
    left to the writer, which says what it met.

    Raises:
        ExportRefusedError: The directory of the file is not a directory that exists.

    """
    protocol = connspec.protocol
    if protocol == "file":
        path = connspec.path
    elif protocol == "duckdb" or protocol.startswith("sqlite"):
        path = connspec.database
    else:
        return
    if not path or path == ":memory:" or path.lower().rstrip("/").endswith(".zarr"):
        return
    # a SQLite database that is a URI (`file:out/obs.sqlite?uri=true`) is not a path
    if protocol.startswith("sqlite") and (
        path.startswith("file:") or (connspec.get_query_param("uri") or "").lower() == "true"
    ):
        return
    # `os.path.expanduser`, as the writers read it: `Path.expanduser` raises for a `~name` that is no user
    directory = Path(os.path.expanduser(path)).parent  # noqa: PTH111
    try:
        found = directory.is_dir()
    except OSError:
        return
    if not found:
        # only DuckDB reads a query in a path; a directory of another target is named as it is
        shown = _redact_path(str(directory)) if protocol == "duckdb" else str(directory)
        msg = f"The directory '{shown}' of the target does not exist: create it first, or name another."
        raise ExportRefusedError(msg)


def refuse_unknown_if_exists(if_exists: str) -> None:
    """Refuse an `if_exists` that is none of the four words, before any sink reads it.

    A sink reads the word by testing the ones it knows, so a fifth was a `replace` for a file, nothing at all for a
    DuckDB table and a `ValueError` of pandas for a SQL one (which also took `delete_rows`, undocumented). The command
    line cannot pass one (`--if-exists` is a choice of the four); a script and `TimeseriesValues.to_target` can.

    Raises:
        ExportRefusedError: `if_exists` is not `replace`, `append`, `fail` or `skip`.

    """
    if if_exists not in IF_EXISTS:
        msg = f"if_exists must be one of {', '.join(repr(word) for word in IF_EXISTS)}, not {if_exists!r}."
        raise ExportRefusedError(msg)


def write_to_target(
    result: ExportMixin, target: str, connspec: ConnectionString, if_exists: IfExists, *, with_metadata: bool = False
) -> None:
    """Hand the result to the sink that writes the target.

    Raises:
        ExportRefusedError: `if_exists` is none of the four words, or `with_metadata` for a target that is not a file:
            it writes a file beside the file, and a database has none.

    """
    refuse_unknown_if_exists(if_exists)
    # a result has `sources` where `Options.with_sources` asked for the files it was read from
    if getattr(result, "sources", None) is not None:
        refuse_sources_without_place(target, connspec, with_metadata=with_metadata)
    sink = find_sink(target, connspec.protocol)
    if sink is _write_file:
        _write_file(result, target, connspec, if_exists, with_metadata=with_metadata)
        return
    if with_metadata:
        refuse_metadata_without_file(target, connspec)
    refuse_missing_directory(connspec)
    sink(result, target, connspec, if_exists)


def _write_alerts(result: DwdWeatherAlertResult, filepath: str, fmt: str, *, pretty: bool) -> None:
    """Write the answer that `render_alerts` gives for `fmt`, which is what the REST API and the command line send.

    So a JSON or a GeoJSON file holds the `metadata` block as the answer does, built by the one function that builds
    it, and a CSV file is bare, as the answer's body is: its block goes beside it, under `with_metadata`. JSON is on one
    line unless `pretty`, as the answer is and as the file always was (a district snapshot: 614 KB, 3.7 MB indented).
    """
    # the module imports the results, which import this one
    from wetterdienst.ui.render import render_alerts  # noqa: PLC0415

    log.info(f"Writing alerts to {fmt} file '{filepath}'")
    content, _ = render_alerts(result, fmt, pretty=pretty)
    # bytes, as `ensure_ascii=False` writes UTF-8 and a text file would translate the newlines on Windows
    Path(filepath).write_bytes(content.encode("utf-8"))


#: the file types of the alerts result, by extension, and the format of each: the answer the REST API gives for it. An
#: alert is nested (areas, parameters, a geometry), so a database has no table for it yet (GH-3706)
ALERT_FILE_FORMATS: dict[str, str] = {".json": "json", ".geojson": "geojson", ".csv": "csv"}


def write_alerts_to_target(
    result: DwdWeatherAlertResult,
    target: str,
    connspec: ConnectionString,
    if_exists: IfExists,
    *,
    with_metadata: bool = False,
    pretty: bool = False,
) -> None:
    """Write the alerts result to the file a target names, by its extension: `.json`, `.geojson` or `.csv`.

    The rules of a file target are those of any result (`_write_file`): `if_exists`, no append, and the sidecar of
    `with_metadata`; the extension is read first, so a file of another type is refused whether it is there or not.

    Raises:
        ExportRefusedError: A target that is not a file (an alert holds several areas and parameters, and no table
            holds that yet), a file type of none of the three, an `if_exists` of none of the four words, or what
            `_write_file` refuses.

    """
    refuse_unknown_if_exists(if_exists)
    if find_sink(target, connspec.protocol) is not _write_file:
        if connspec.protocol == "file":
            # `FILE://x.csv`: the sink reads the scheme in lower case only, and is not a database
            msg = f"a file target is written as file://, in lower case, and not as '{target.split(':', 1)[0]}://'"
        else:
            msg = (
                "the alerts result is written to a file only (file://alerts.json, alerts.geojson or alerts.csv); "
                f"a {connspec.protocol or 'database'} target is refused, as an alert holds several areas and "
                "parameters and there is no table for it"
            )
        raise ExportRefusedError(msg)
    writers = {
        extension: functools.partial(_write_alerts, fmt=fmt, pretty=pretty)
        for extension, fmt in ALERT_FILE_FORMATS.items()
    }
    _write_file(result, target, connspec, if_exists, with_metadata=with_metadata, writers=writers)


def _write_storm_cells(result: DwdStormCellsResult, filepath: str, fmt: str, *, pretty: bool) -> None:
    """Write the answer `render_storm_cells` gives for `fmt`, which is what the REST API and the command line send."""
    # the module imports the results, which import this one
    from wetterdienst.ui.render import render_storm_cells  # noqa: PLC0415

    log.info(f"Writing storm cells to {fmt} file '{filepath}'")
    content, _ = render_storm_cells(result, fmt, pretty=pretty)
    # bytes, as `ensure_ascii=False` writes UTF-8 and a text file would translate the newlines on Windows
    Path(filepath).write_bytes(content.encode("utf-8"))


#: the file types of the storm cells result, by extension, and the format of each: the answer the REST API gives for it.
#: A cell is nested (an outline, a track), so a database has no table for it yet
STORM_CELLS_FILE_FORMATS: dict[str, str] = {".json": "json", ".geojson": "geojson", ".csv": "csv"}


def write_storm_cells_to_target(
    result: DwdStormCellsResult,
    target: str,
    connspec: ConnectionString,
    if_exists: IfExists,
    *,
    with_metadata: bool = False,
    pretty: bool = False,
) -> None:
    """Write the storm cells result to the file a target names, by its extension: `.json`, `.geojson` or `.csv`.

    The rules of a file target are those of any result (`_write_file`): `if_exists`, no append, and the sidecar of
    `with_metadata`; the extension is read first, so a file of another type is refused whether it is there or not.

    Raises:
        ExportRefusedError: A target that is not a file (a cell holds an outline and a track, and no table holds that
            yet), a file type of none of the three, an `if_exists` of none of the four words, or what `_write_file`
            refuses.

    """
    refuse_unknown_if_exists(if_exists)
    if find_sink(target, connspec.protocol) is not _write_file:
        if connspec.protocol == "file":
            # `FILE://x.csv`: the sink reads the scheme in lower case only, and is not a database
            msg = f"a file target is written as file://, in lower case, and not as '{target.split(':', 1)[0]}://'"
        else:
            msg = (
                "the storm cells result is written to a file only (file://cells.json, cells.geojson or cells.csv); "
                f"a {connspec.protocol or 'database'} target is refused, as a cell holds an outline and a track and "
                "there is no table for it"
            )
        raise ExportRefusedError(msg)
    writers = {
        extension: functools.partial(_write_storm_cells, fmt=fmt, pretty=pretty)
        for extension, fmt in STORM_CELLS_FILE_FORMATS.items()
    }
    _write_file(result, target, connspec, if_exists, with_metadata=with_metadata, writers=writers)


def refuse_metadata_without_file(target: str, connspec: ConnectionString) -> None:
    """Refuse `with_metadata` for a target that is not a file: the metadata goes beside a file, and a database has none.

    It depends on the target alone, so a caller that has not fetched anything yet (the command line) asks it first.

    Raises:
        ExportRefusedError: The target is not a file.

    """
    if find_sink(target, connspec.protocol) is not _write_file:
        msg = (
            "with_metadata writes the metadata beside a file target (file://...); "
            f"a {connspec.protocol or 'database'} target has no file to write it beside"
        )
        raise ExportRefusedError(msg)


def refuse_sources_without_place(
    target: str, connspec: ConnectionString, *, with_metadata: bool, advice: str = "add with_metadata"
) -> None:
    """Refuse `with_sources` for a target that would drop the list of the files read (GH-4802).

    The list is part of the `metadata` block, which a Parquet, NetCDF or Zarr file holds by itself and any other file
    gets beside it under `with_metadata`. A database holds the records only. A file of a type nothing here writes is
    left to the writer to refuse. It depends on the target and the flag alone, so it is asked before a download.
    `advice` says how to keep the list beside a bare file, which differs for the walk over the stations.

    Raises:
        ExportRefusedError: The target has no place for the list.

    """
    if find_sink(target, connspec.protocol) is not _write_file:
        msg = (
            f"Invalid `with_sources`: a {connspec.protocol or 'database'} target has no place for the list; "
            f"write a .parquet, .nc or .zarr file, or, for a file of records, {advice}; or leave with_sources out."
        )
        raise ExportRefusedError(msg)
    extension = next((ext for ext in FILE_WRITERS if connspec.path.lower().endswith(ext)), None)
    if extension is None or extension in SELF_DESCRIBING or with_metadata:
        return
    msg = (
        f"Invalid `with_sources`: a {extension} file has no place for the list; {advice}, which writes it "
        f"to <file>{SIDECAR_SUFFIX}, or write a .parquet, .nc or .zarr file."
    )
    raise ExportRefusedError(msg)


def find_sink(target: str, protocol: str) -> Sink:
    """Name the sink that writes the target: the scheme it starts with, else the protocol it names, else SQLAlchemy."""
    if protocol.startswith("influxdb"):
        return SINKS["influxdb"]
    for scheme, sink in SINKS.items():
        if scheme != "influxdb" and target.startswith(f"{scheme}://"):
            return sink
    return _write_sqlalchemy
