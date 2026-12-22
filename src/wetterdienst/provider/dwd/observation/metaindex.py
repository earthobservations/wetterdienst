# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Metadata for DWD climate observations."""

from __future__ import annotations

import logging
from io import StringIO
from typing import TYPE_CHECKING

import polars as pl

from wetterdienst.exceptions import MetaFileFormatError
from wetterdienst.metadata.cache import CacheExpiry
from wetterdienst.metadata.period import Period
from wetterdienst.provider.dwd.observation.fileindex import (
    DescriptionFileMissingError,
    _build_url_from_dataset_and_period,
    _create_file_index_for_dwd_server,
    forget_description_missing,
    station_ids_of_files,
)
from wetterdienst.provider.dwd.observation.metadata import DWD_URBAN_DATASETS, DwdObservationMetadata
from wetterdienst.util.archive import open_zip
from wetterdienst.util.network import File, download_file, download_files
from wetterdienst.util.polars_util import read_csv_without_header

if TYPE_CHECKING:
    from wetterdienst.model.metadata import DatasetModel
    from wetterdienst.settings import Settings

log = logging.getLogger(__name__)

DWD_COLUMN_NAMES_MAPPING = {
    "column_1": "station_id",
    "column_2": "start_timestamp",
    "column_3": "end_timestamp",
    "column_4": "elevation",
    "column_5": "latitude",
    "column_6": "longitude",
    "column_7": "name",
    "column_8": "region",
}


def create_meta_index_for_climate_observations(
    dataset: DatasetModel,
    period: Period,
    settings: Settings,
) -> pl.LazyFrame:
    """Create metadata DataFrame for climate observations."""
    cond1 = dataset == DwdObservationMetadata["minute_1"]["precipitation"] and period == Period.HISTORICAL
    cond2 = dataset == DwdObservationMetadata["subdaily"]["wind_extreme"]
    cond3 = dataset in DWD_URBAN_DATASETS
    if cond1:
        meta_index = _create_meta_index_for_1minute_historical_precipitation(settings)
    elif cond2:
        meta_index = _create_meta_index_for_subdaily_extreme_wind(period, settings)
    elif cond3:
        # The climate_urban station lists frequently leave optional fields (von_datum, bis_datum,
        # Bundesland, Abgabe) blank, so whitespace-splitting misaligns the columns -- the urban path
        # locates fields by their content instead (see _read_meta_df_urban). The period is passed
        # through like anywhere else; _build_url_from_dataset_and_period knows which urban datasets
        # have a directory per period.
        meta_index = _create_meta_index_for_climate_observations(dataset, period, settings, urban=True)
    else:
        meta_index = _create_meta_index_for_climate_observations(dataset, period, settings)
    # If no region column available, take the region from daily historical
    # precipitation
    if cond1:
        try:
            mdp = _create_meta_index_for_climate_observations(
                DwdObservationMetadata["daily"]["precipitation_more"],
                Period.HISTORICAL,
                settings=settings,
            )
        except DescriptionFileMissingError as e:
            # the ids its files carry are those of the daily stations, not of the 1 minute ones the skip hides: the
            # period is skipped for the daily directory, and any id may be one of its stations (GH-3834)
            raise DescriptionFileMissingError(e.url, e.what) from e
        meta_index = meta_index.join(
            other=mdp.select(["station_id", "region"]),
            on=["station_id"],
            how="left",
            maintain_order="left",
        )
    meta_index = meta_index.sort(by=["station_id"], maintain_order=True)
    # The climate_urban lists frequently leave von_datum/bis_datum blank; parse those leniently so
    # blanks become null instead of raising. The well-formed non-urban lists keep strict parsing so a
    # malformed date still fails loudly.
    strict_dates = not cond3
    return meta_index.with_columns(
        pl.lit(dataset.resolution.name, dtype=pl.String).alias("resolution"),
        pl.lit(dataset.name, dtype=pl.String).alias("dataset"),
        pl.col("start_timestamp").str.to_datetime("%Y%m%d", time_zone="UTC", strict=strict_dates),
        pl.col("end_timestamp").str.to_datetime("%Y%m%d", time_zone="UTC", strict=strict_dates),
    )


def _create_meta_index_for_climate_observations(
    dataset: DatasetModel,
    period: Period,
    settings: Settings,
    *,
    urban: bool = False,
) -> pl.LazyFrame:
    """Create metadata DataFrame for climate observations."""
    url = _build_url_from_dataset_and_period(dataset, period)
    df_files = _create_file_index_for_dwd_server(url, settings=settings, ttl=CacheExpiry.METAINDEX)
    # the directory of 2022 holds a second station list (`5min_rr_Beschreibung_Stationen.txt`), so the search for the
    # meta file leaves that directory out. DWD still publishes that list (December 2026)
    if dataset == DwdObservationMetadata.minute_5.precipitation and period == Period.HISTORICAL:
        df_files = df_files.filter(pl.col("url").str.split("/").list.get(-2) != "2022")
    # Find the one meta file from the files listed on the server
    names = df_files.select("filename").collect(background=False).get_column("filename").to_list()
    df_files = df_files.filter(pl.col("filename").str.to_lowercase().str.contains(r".*beschreibung.*\.txt"))
    df_files = df_files.collect(background=False)
    if not isinstance(df_files, pl.DataFrame):
        msg = "Expected a DataFrame after collect()"
        raise TypeError(msg)
    if df_files.is_empty():
        forget_description_missing(url, settings, CacheExpiry.METAINDEX)
        raise DescriptionFileMissingError(url, station_ids=station_ids_of_files(names))
    meta_file = df_files.get_column("url").to_list()[0]
    file = download_file(
        url=meta_file,
        cache_dir=settings.cache_dir,
        ttl=CacheExpiry.METAINDEX,
        client_kwargs=settings.fsspec_client_kwargs,
        cache_disable=settings.cache_disable,
        use_certifi=settings.use_certifi,
    )
    file.raise_if_exception()
    return _read_meta_df(file, urban=urban)


def _read_meta_df(file: File, *, urban: bool = False) -> pl.LazyFrame:
    """Read meta file into DataFrame."""
    if isinstance(file.content, Exception):
        return pl.LazyFrame()
    if urban:
        return _read_meta_df_urban(file.content.readlines())
    lines = file.content.readlines()[2:]
    first = lines[0].decode("latin-1")
    if first.startswith("SP"):
        # Skip first line if it contains a header
        lines = lines[1:]
    lines = [line.decode("latin-1") for line in lines]
    lines_split = [line.split() for line in lines]
    # drop the last column where it is "Frei": rows of that kind are still in the station lists of every dataset of the
    # climate directory (all 98 lists checked in December 2026)
    lines_split = [line[:-1] if line[-1] == "Frei" else line for line in lines_split]
    lines_csv = [_create_csv_line(line) for line in lines_split]
    text = "\n".join(lines_csv)
    df = read_csv_without_header(StringIO(text), infer_schema_length=0)
    return df.rename(mapping=lambda col: DWD_COLUMN_NAMES_MAPPING.get(col, col)).lazy()


def _create_csv_line(columns: list[str]) -> str:
    """Create a CSV line from a list of columns.

    The length of the columns list is checked and if it is greater than 8, the station name is
    concatenated from the last columns and the columns are adjusted accordingly.
    """
    num_columns = len(columns)
    if num_columns > 8:
        excess_columns = num_columns - 8
        station_name = " ".join(columns[-excess_columns - 2 : -1])
        columns = [*columns[: -excess_columns - 2], station_name, *columns[-1:]]
    if num_columns == 7:
        # if there are only 7 columns, fill up to_date with empty string
        columns.insert(2, "")
    station_name = columns[-2]
    if "," in station_name:
        columns[-2] = f'"{station_name}"'
    return ",".join(columns)


def _read_meta_df_urban(raw_lines: list[bytes]) -> pl.LazyFrame:
    """Read a climate_urban station-description file into a DataFrame.

    These lists carry the standard header (Stations_id, von_datum, bis_datum, Stationshoehe,
    geoBreite, geoLaenge, Stationsname, Bundesland[, Abgabe]) but frequently leave the optional
    von_datum/bis_datum (and, for the 10-minute lists, the trailing Bundesland/Abgabe) fields
    blank. Whitespace-splitting then yields a varying number of tokens, so the fields are located
    by their content instead: latitude and longitude are the first two decimal tokens, the elevation
    is the token before them, and any 8-digit tokens ahead of the elevation are the dates. Station and
    Bundesland names in these lists are single hyphenated tokens (e.g. "Freiburg-Mitte",
    "Baden-Wuerttemberg"), so the token right after longitude is the name and the remainder (if
    present, and after dropping a trailing "Frei" Abgabe marker) is the region.

    Raises MetaFileFormatError if a row does not match these content assumptions (fewer than two
    decimal tokens, or a decimal-valued elevation) so a changed DWD layout fails loudly instead of
    silently shifting every field.
    """
    records = []
    for raw in raw_lines[2:]:
        line = raw.decode("latin-1")
        if not line.strip():
            continue
        tokens = line.split()
        decimals = [i for i, token in enumerate(tokens) if "." in token]
        if len(decimals) < 2:
            msg = f"Expected latitude and longitude as decimal tokens in climate_urban station row: {line!r}"
            raise MetaFileFormatError(msg)
        lat_idx, lon_idx = decimals[0], decimals[1]
        elevation_idx = lat_idx - 1
        if elevation_idx < 1 or "." in tokens[elevation_idx]:
            msg = f"Expected an integer elevation before the coordinates in climate_urban station row: {line!r}"
            raise MetaFileFormatError(msg)
        dates = [token for token in tokens[1:elevation_idx] if len(token) == 8 and token.isdigit()]
        trailing = tokens[lon_idx + 1 :]
        if trailing and trailing[-1] == "Frei":
            trailing = trailing[:-1]
        records.append(
            {
                "station_id": tokens[0],
                "start_timestamp": dates[0] if dates else "",
                "end_timestamp": dates[1] if len(dates) > 1 else "",
                "elevation": tokens[elevation_idx],
                "latitude": tokens[lat_idx],
                "longitude": tokens[lon_idx],
                "name": trailing[0] if trailing else "",
                "region": " ".join(trailing[1:]),
            }
        )
    columns = ("station_id", "start_timestamp", "end_timestamp", "elevation", "latitude", "longitude", "name", "region")
    return pl.DataFrame(records, schema=dict.fromkeys(columns, pl.String)).lazy()


def _create_meta_index_for_subdaily_extreme_wind(period: Period, settings: Settings) -> pl.LazyFrame:
    """Create metadata DataFrame for subdaily wind extreme."""
    dataset = DwdObservationMetadata.subdaily.wind_extreme
    url = _build_url_from_dataset_and_period(dataset, period)
    df_files = _create_file_index_for_dwd_server(url, settings, CacheExpiry.TWELVE_HOURS)
    names = df_files.select("filename").collect(background=False).get_column("filename").to_list()
    df_files = df_files.filter(pl.col("filename").str.to_lowercase().str.contains(r".*beschreibung.*\.txt"))
    # Find the one meta file of each of the two series from the files listed on the server. A directory that lists
    # files and no description of one of them is a period the lookup goes without (GH-3834), as for any other dataset
    meta_files: dict[str, str] = {}
    for series in ("fx3", "fx6"):
        df_series = df_files.filter(pl.col("filename").str.to_lowercase().str.contains(series, literal=True)).collect(
            background=False
        )
        if not isinstance(df_series, pl.DataFrame):
            msg = "Expected a DataFrame after collect()"
            raise TypeError(msg)
        if df_series.is_empty():
            forget_description_missing(url, settings, CacheExpiry.TWELVE_HOURS)
            raise DescriptionFileMissingError(url, f"{series.upper()} meta file", station_ids_of_files(names))
        meta_files[series] = df_series.get_column("url").to_list()[0]
    meta_file_fx3, meta_file_fx6 = meta_files["fx3"], meta_files["fx6"]
    file_fx3 = download_file(
        url=meta_file_fx3,
        cache_dir=settings.cache_dir,
        ttl=CacheExpiry.METAINDEX,
        client_kwargs=settings.fsspec_client_kwargs,
        cache_disable=settings.cache_disable,
        use_certifi=settings.use_certifi,
    )
    file_fx6 = download_file(
        url=meta_file_fx6,
        cache_dir=settings.cache_dir,
        ttl=CacheExpiry.METAINDEX,
        client_kwargs=settings.fsspec_client_kwargs,
        cache_disable=settings.cache_disable,
        use_certifi=settings.use_certifi,
    )
    # a failed download, a lost connection included (GH-2640), is raised: read as it is, it would
    # fail further down on a join or an archive that is no archive
    file_fx3.raise_if_exception()
    file_fx6.raise_if_exception()
    df_fx3 = _read_meta_df(file_fx3)
    df_fx6 = _read_meta_df(file_fx6)
    df_fx6 = df_fx6.join(df_fx3.select("station_id"), on=["station_id"], how="inner")
    return pl.concat([df_fx3, df_fx6])


def _create_meta_index_for_1minute_historical_precipitation(settings: Settings) -> pl.LazyFrame:
    """Create metadata DataFrame for 1minute precipitation historical."""
    url = (
        "https://opendata.dwd.de/climate_environment/CDC/observations_germany/climate/1_minute/precipitation/meta_data/"
    )
    df_files = _create_file_index_for_dwd_server(url, settings=settings, ttl=CacheExpiry.METAINDEX)
    df_files = df_files.with_columns(
        pl.col("filename").str.split("_").list.last().str.split(".").list.first().alias("station_id"),
    )
    df_urls_and_station_ids = df_files.select(["url", "station_id"]).collect(background=False)
    if not isinstance(df_urls_and_station_ids, pl.DataFrame):
        msg = "Expected a DataFrame after collect()"
        raise TypeError(msg)
    urls_and_station_ids = df_urls_and_station_ids.rows()
    remote_files = [url for url, _ in urls_and_station_ids]
    files = download_files(
        urls=remote_files,
        cache_dir=settings.cache_dir,
        ttl=CacheExpiry.NO_CACHE,
        client_kwargs=settings.fsspec_client_kwargs,
        cache_disable=settings.cache_disable,
        use_certifi=settings.use_certifi,
    )
    # a failed download, a lost connection included (GH-2640), is raised rather than parsed as an archive
    for file in files:
        file.raise_if_exception()
    dfs = [
        _parse_geo_metadata(file=file, station_id=station_id)
        for file, (_, station_id) in zip(files, urls_and_station_ids, strict=False)
    ]
    df = pl.concat(dfs)
    df = df.with_columns(pl.all().str.strip_chars())
    # DWD leaves `bis_datum` blank for the position a station still stands at, so a station still
    # reporting has no end: null, as other providers give it, rather than the day before the call
    df = df.with_columns(pl.when(pl.col("end_timestamp").ne("")).then(pl.col("end_timestamp")).alias("end_timestamp"))
    # Make station id str
    return df.with_columns(pl.col("station_id").cast(str).str.pad_start(5, "0"))


def _parse_geo_metadata(file: File, station_id: str) -> pl.LazyFrame:
    """Parse metadata file into DataFrame."""
    zfs = open_zip(file)
    file = zfs.open(f"Metadaten_Geographie_{station_id}.txt").read()
    df = _parse_zipped_data_into_df(file)
    df = df.rename(
        mapping={
            "Stations_id": "station_id",
            "Stationshoehe": "elevation",
            "Geogr.Breite": "latitude",
            "Geogr.Laenge": "longitude",
            "von_datum": "start_timestamp",
            "bis_datum": "end_timestamp",
            "Stationsname": "name",
        },
    )
    df = df.with_columns(pl.col("start_timestamp").first().cast(str), pl.col("end_timestamp").cast(str))
    df = df.last()
    return df.select(
        pl.col("station_id"),
        pl.col("start_timestamp"),
        pl.col("end_timestamp"),
        pl.col("elevation"),
        pl.col("latitude"),
        pl.col("longitude"),
        pl.col("name"),
    )


def _parse_zipped_data_into_df(file: bytes) -> pl.LazyFrame:
    """Parse zipped data into DataFrame."""
    try:
        file_decoded = file.decode("utf-8")
    except UnicodeDecodeError:
        file_decoded = file.decode("ISO-8859-1")
    return pl.read_csv(
        source=StringIO(file_decoded),
        separator=";",
        null_values=["-999"],
    ).lazy()
