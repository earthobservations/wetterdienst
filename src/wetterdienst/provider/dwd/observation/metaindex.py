# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Metadata for DWD climate observations."""

from __future__ import annotations

import logging
import re
from io import BytesIO, StringIO
from typing import TYPE_CHECKING, cast

import polars as pl

from wetterdienst.exceptions import DownloadError, MetaFileFormatError
from wetterdienst.metadata.cache import CacheExpiry
from wetterdienst.metadata.period import Period
from wetterdienst.provider.dwd.observation.fileindex import (
    DescriptionFileMissingError,
    EmptyListingError,
    _build_url_from_dataset_and_period,
    _create_file_index_for_dwd_server,
    forget_description_missing,
    forget_listing_of_missing_file,
    station_ids_of_files,
)
from wetterdienst.provider.dwd.observation.metadata import DWD_URBAN_DATASETS, DwdObservationMetadata
from wetterdienst.util.network import File, download_file, drop_unreadable_download
from wetterdienst.util.polars_util import read_csv_without_header

if TYPE_CHECKING:
    from collections.abc import Callable

    from wetterdienst.model.metadata import DatasetModel
    from wetterdienst.settings import Settings

log = logging.getLogger(__name__)

#: the name of a description of stations, in lower case
_STATION_LIST_NAME = r".*beschreibung.*\.txt"

#: the datasets whose historical directory holds a directory per year, and whose lists of stations are in those
DATASETS_WITH_LISTS_BY_YEAR = (
    DwdObservationMetadata.minute_1.precipitation,
    DwdObservationMetadata.minute_5.precipitation,
)

#: how the row of a station starts: its id of five digits, or a number followed by the date its record starts or by
#: the coordinates further on
_STATION_ROW = re.compile(r"\d{5}(?!\d)|\s*\d+\s+(\d{8}\s|.*\d\.\d+\s+-?\d+\.\d)")
#: what every row of a station has: latitude, longitude and a name
_POSITION_AND_NAME = re.compile(r"\s-?\d+\.\d+\s+-?\d+\.\d+\s+\S")
#: what the rows of all lists but those of climate_urban have: a region behind the name
_NAME_AND_REGION = re.compile(r"\s-?\d+\.\d+\s+-?\d+\.\d+\s+\S+\s+\S")
#: where the column of the region begins in a row of a list
_REGION_START = 102
#: where the last column of the lists, `Abgabe`, begins: they are of fixed width and the region ends before it
_ABGABE_START = 143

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
    on_missing_list: Callable[[EmptyListingError | DescriptionFileMissingError, frozenset[str]], None] | None = None,
) -> pl.LazyFrame:
    """Create metadata DataFrame for climate observations.

    `on_missing_list` is called where stations may be missing for want of the list of another directory, with those
    stations: the historical 1 and 5 minute precipitation without the list of `recent`.
    """
    cond1 = period == Period.HISTORICAL and dataset in DATASETS_WITH_LISTS_BY_YEAR
    cond2 = dataset == DwdObservationMetadata["subdaily"]["wind_extreme"]
    cond3 = dataset in DWD_URBAN_DATASETS
    if cond1:
        meta_index = _create_meta_index_for_lists_by_year(dataset, settings, on_missing_list)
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
    """Create metadata DataFrame for climate observations.

    The directory has one description of its stations, but for two kinds of files beside it:

    - `..._Stationen_partner.txt` (the `now` directories of the 1 and 5 minute precipitation) lists the stations of
      partners, some of which the main list does not have. It is read with the main one, which is the one kept for a
      station that both list (GH-5026).
    - a name beginning with `_` is a leftover of DWD's that it does not overwrite (the `now` directory of the urban
      extreme wind held a `_Beschreibung_Stationen.txt` of 2026-07-21 on 2026-12-24), as for the data files. It is
      read only where there is no other.
    """
    url = _build_url_from_dataset_and_period(dataset, period)
    df_files = _create_file_index_for_dwd_server(url, settings=settings, ttl=CacheExpiry.METAINDEX)
    # Find the one meta file from the files listed on the server
    names = df_files.select("filename").collect(background=False).get_column("filename").to_list()
    df_files = df_files.filter(pl.col("filename").str.to_lowercase().str.contains(_STATION_LIST_NAME))
    df_files = df_files.collect(background=False)
    if not isinstance(df_files, pl.DataFrame):
        msg = "Expected a DataFrame after collect()"
        raise TypeError(msg)
    if df_files.is_empty():
        forget_description_missing(url, settings, CacheExpiry.METAINDEX)
        raise DescriptionFileMissingError(url, station_ids=station_ids_of_files(names))
    urls = dict(zip(df_files.get_column("filename"), df_files.get_column("url"), strict=True))
    current = {name: file_url for name, file_url in urls.items() if not name.startswith("_")} or urls
    partners = [file_url for name, file_url in current.items() if name.lower().endswith("_partner.txt")]
    mains = [file_url for file_url in current.values() if file_url not in partners]
    if not mains:
        mains, partners = partners, []
    meta_index = _read_station_list(mains[0], settings, urban=urban)
    others = [df for partner in partners if (df := _read_list_if_any(partner, settings, urban=urban)) is not None]
    if not others:
        return meta_index
    frames = [meta_index, *(df.lazy() for df in others)]
    return pl.concat(frames).unique(subset=["station_id"], keep="first", maintain_order=True)


def _read_station_list(url: str, settings: Settings, *, urban: bool = False) -> pl.LazyFrame:
    """Download and read one description of stations."""
    file = download_file(
        url=url,
        cache_dir=settings.cache_dir,
        ttl=CacheExpiry.METAINDEX,
        client_kwargs=settings.fsspec_client_kwargs,
        cache_disable=settings.cache_disable,
        use_certifi=settings.use_certifi,
    )
    file.raise_if_exception()
    content = cast("BytesIO", file.content)  # raised above where it is a failure
    lines = content.readlines()
    content.seek(0)
    # under the two lines of the head, or three where the first names the columns once more
    if not any(line.strip() and not line.startswith(b"SP") for line in lines[2:]):
        directory = url.rsplit("/", maxsplit=1)[0] + "/"
        error = DescriptionFileMissingError(directory)
        # a body caught while DWD was writing it, which the cache would otherwise keep for 12 hours (GH-4957)
        drop_unreadable_download(error, file=file)
        raise error
    return _read_meta_df(file, urban=urban)


def _read_list_if_any(url: str, settings: Settings, *, urban: bool = False) -> pl.DataFrame | None:
    """Read a list that can be done without (of a year directory, of partners), None where it names none or is gone."""
    try:
        return _read_station_list(url, settings, urban=urban).collect(background=False)
    except DescriptionFileMissingError:
        log.info("The list of stations %s names none, so it is passed over.", url)
    except DownloadError as e:
        if not isinstance(e.__cause__, FileNotFoundError):
            raise
        # renamed or withdrawn since the listing that names it
        forget_listing_of_missing_file(e.url, settings, CacheExpiry.METAINDEX)
        log.info("The list of stations %s is gone, so it is passed over.", url)
    return None


def _create_meta_index_for_lists_by_year(
    dataset: DatasetModel,
    settings: Settings,
    on_missing_list: Callable[[EmptyListingError | DescriptionFileMissingError, frozenset[str]], None] | None,
) -> pl.LazyFrame:
    """Create metadata DataFrame for the historical 1 and 5 minute precipitation.

    Their historical directory holds a directory per year, of which some have a description of the stations, and no
    one list names every station with files. A station is described by the first of these that lists it:

    - the list of the newest year directory that has one with stations (a year that has begun may have none yet);
    - where a station with files is in neither that nor the list of `recent`, the list of the year before it, that
      one only: for a new year's list that is not complete yet, and for stations DWD has left out of the newest;
    - the list of the `recent` directory, which has the stations that report now.

    A `recent` directory that is empty, has no list or answers it with a 404 is done without, and `on_missing_list`
    is told of the stations with files that no list then names; a server that fails is raised, as for any listing.

    Where no year directory has a list, one beside them is read (5 minutes has one). `end_timestamp` of a station is
    what its list says, for one that still reports the date of the list.
    """
    url = _build_url_from_dataset_and_period(dataset, Period.HISTORICAL)
    df_files = _create_file_index_for_dwd_server(url, settings=settings, ttl=CacheExpiry.METAINDEX).collect(
        background=False
    )
    # by the directory below `historical/`, the first list of each by name; "" is the one beside the years
    lists: dict[str, str] = {}
    descriptions = df_files.filter(pl.col("filename").str.to_lowercase().str.contains(_STATION_LIST_NAME))
    for file_url in sorted(descriptions.get_column("url")):
        lists.setdefault(file_url.removeprefix(url).rpartition("/")[0], file_url)
    newest_first = [lists[directory] for directory in sorted(lists, reverse=True)]
    readable = (df for list_url in newest_first if (df := _read_list_if_any(list_url, settings)) is not None)
    newest = next(readable, None)
    if newest is None:
        forget_description_missing(url, settings, CacheExpiry.METAINDEX)
        # the lists are in the year directories, whose listings are kept under their own URLs
        for directory in df_files.get_column("url").str.replace(r"[^/]*$", "").unique():
            forget_listing_of_missing_file(directory, settings, CacheExpiry.METAINDEX)
        names = df_files.get_column("filename").to_list()
        raise DescriptionFileMissingError(url, station_ids=station_ids_of_files(names))
    files = _spans_of_historical_files(df_files)
    with_files = set(files.get_column("station_id"))
    frames = [newest]
    no_recent: EmptyListingError | DescriptionFileMissingError | None = None
    try:
        recent = _create_meta_index_for_climate_observations(dataset, Period.RECENT, settings).collect(background=False)
    except (EmptyListingError, DescriptionFileMissingError) as e:
        log.info("No list of the recent stations at %s, so the historical ones alone are read.", e.url)
        no_recent, recent = e, newest.clear()
    except DownloadError as e:
        # a list that the listing names and the server does not have has been renamed or withdrawn since: it is
        # done without like one that is not listed. A server that fails otherwise is raised
        if not isinstance(e.__cause__, FileNotFoundError):
            raise
        forget_listing_of_missing_file(e.url, settings, CacheExpiry.METAINDEX)
        log.info("The list of the recent stations is gone (%s), so the historical ones alone are read.", e.url)
        no_recent = DescriptionFileMissingError(_build_url_from_dataset_and_period(dataset, Period.RECENT))
        recent = newest.clear()
    unlisted = with_files - set(newest.get_column("station_id")) - set(recent.get_column("station_id"))
    if unlisted and (older := next(readable, None)) is not None:
        frames.append(older)
        unlisted -= set(older.get_column("station_id"))
    if no_recent and unlisted and on_missing_list:
        on_missing_list(no_recent, frozenset(unlisted))
    meta_index = pl.concat([*frames, recent]).unique(subset=["station_id"], keep="first", maintain_order=True)
    return _widen_to_files(meta_index, files).lazy()


def _spans_of_historical_files(df_files: pl.DataFrame) -> pl.DataFrame:
    """Give for each station the dates that the names of its historical files carry, as `YYYYMMDD`."""
    return (
        df_files.select(pl.col("filename").str.extract_groups(r"_(\d{5})_(\d{8})_(\d{8})_hist").alias("file"))
        .unnest("file")
        .drop_nulls()
        .rename({"1": "station_id", "2": "from", "3": "to"})
        .group_by("station_id")
        .agg(first_from=pl.col("from").min(), last_from=pl.col("from").max(), last_to=pl.col("to").max())
    )


def _widen_to_files(meta_index: pl.DataFrame, files: pl.DataFrame) -> pl.DataFrame:
    """Widen the dates of a station to what its historical files cover.

    The lists of the year directories state some records shorter than the files show: 5 minute starts after readings
    of the first file (00161 is listed from 2011-08-31 and reads on the 30th), for hundreds of stations years after
    it, and 1 minute station 00181 ends in 2000 with files up to 2007. A window there would leave the station out.
    A start after the first day of the first file is that day. An end moves only to a file that begins after it: the
    listed ends hold within the last file, and are compared with a buffer of days.
    """
    return (
        meta_index.join(files, on="station_id", how="left", maintain_order="left")
        .with_columns(
            start_timestamp=pl.when(pl.col("first_from") < pl.col("start_timestamp"))
            .then(pl.col("first_from"))
            .otherwise(pl.col("start_timestamp")),
            end_timestamp=pl.when(pl.col("last_from") > pl.col("end_timestamp"))
            .then(pl.col("last_to"))
            .otherwise(pl.col("end_timestamp")),
        )
        .drop("first_from", "last_from", "last_to")
    )


def _read_meta_df(file: File, *, urban: bool = False) -> pl.LazyFrame:
    """Read meta file into DataFrame."""
    if isinstance(file.content, Exception):
        return pl.LazyFrame()
    if urban:
        return _read_meta_df_urban(file.content.readlines())
    rows = _station_rows(file.content.readlines())
    lines_split = [row.split() for row in rows]
    # drop the last column where it is "Frei", which a row that is not padded to the width of the columns still has
    lines_split = [line[:-1] if line[-1] == "Frei" else line for line in lines_split]
    for row, line in zip(rows, lines_split, strict=True):
        # all but the end date, which may be blank; less would be read as a station with shifted fields
        # a row of the full width also shows by its columns that the region is missing, behind a name of several words
        no_region = len(row) >= _ABGABE_START and not row[_REGION_START:_ABGABE_START].strip()
        if len(line) < 7 or no_region or not _NAME_AND_REGION.search(row):
            msg = f"Expected at least 7 fields, a name and a region in station row: {row!r}"
            raise MetaFileFormatError(msg)
    lines_csv = [_create_csv_line(line) for line in lines_split]
    text = "\n".join(lines_csv)
    df = read_csv_without_header(StringIO(text), infer_schema_length=0)
    return df.rename(mapping=lambda col: DWD_COLUMN_NAMES_MAPPING.get(col, col)).lazy()


def _station_rows(raw_lines: list[bytes]) -> list[str]:
    """Give the rows of the stations of a list, without its head and without the column `Abgabe`.

    Blank lines and lines that continue a row are passed over: since 2026-12-28 the list of the recent daily values has
    the operators of a station in `Abgabe`, with a line break inside (GH-5217). Raises MetaFileFormatError where
    a row has no coordinates with a name behind them, and where there are lines and none of them is the row of a
    station.
    """
    # the first two lines are the header and its ruler; the bytes break at line ends only, unlike str.splitlines
    lines = [line.decode("latin-1") for line in raw_lines[2:]]
    rows = [
        # cut only between two columns, so that a list of another layout keeps its whole region
        line[:_ABGABE_START] if line[_ABGABE_START - 1 : _ABGABE_START] == " " else line
        for line in lines
        if _STATION_ROW.match(line)
    ]
    # a first line starting with SP names the columns once more
    if not rows and any(line.strip() and not line.startswith("SP") for line in lines):
        msg = "Expected rows of stations in the list of stations, found none"
        raise MetaFileFormatError(msg)
    for row in rows:
        if not _POSITION_AND_NAME.search(row):
            msg = f"Expected latitude, longitude and a name in station row: {row!r}"
            raise MetaFileFormatError(msg)
    return rows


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
    for line in _station_rows(raw_lines):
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
