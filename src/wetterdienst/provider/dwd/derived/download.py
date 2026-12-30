# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Download climate derived data from DWD server."""

from __future__ import annotations

import logging
from io import BytesIO
from typing import TYPE_CHECKING
from zipfile import BadZipFile

from wetterdienst.exceptions import ProductFileNotFoundError
from wetterdienst.metadata.cache import CacheExpiry
from wetterdienst.provider.dwd.expiry import file_expiry
from wetterdienst.provider.dwd.observation.fileindex import forget_listing_of_missing_file
from wetterdienst.provider.dwd.product_file import check_header
from wetterdienst.util.archive import gunzip, open_zip
from wetterdienst.util.network import File, download_files, naming_unreadable_download
from wetterdienst.util.response_warnings import SkipCause, note_skipped_download

if TYPE_CHECKING:
    import polars as pl

    from wetterdienst.metadata.period import Period
    from wetterdienst.settings import Settings

log = logging.getLogger(__name__)


def download_climate_derived_data(
    remote_files: pl.Series,
    settings: Settings,
    period: Period | None = None,
) -> list[File]:
    """Download climate derived data from DWD server.

    The files of the `historical` period are final by name and are kept a week, those of any other period (or of none
    named) five minutes (GH-3929).
    """
    files = download_files(
        urls=remote_files.to_list(),
        cache_dir=settings.cache_dir,
        ttl=file_expiry(period),
        client_kwargs=settings.fsspec_client_kwargs,
        cache_disable=settings.cache_disable,
        use_certifi=settings.use_certifi,
    )
    # a 404 is a file that is not there, and is dropped; any other failure -- a timeout, a 5xx after
    # the retries -- is an outage, which dropped would read as a station without data (GH-2430). The files are the
    # ones the file index listed, so a 404 is one withdrawn (or renamed) since, which leaves the station's values
    # missing: the provider lets it go, and says so
    for file in files:
        if file.status != 404:
            file.raise_if_exception()
        else:
            note_skipped_download(SkipCause.WITHDRAWN)
            # the listing is what named the file: drop it, so that the next request lists the directory again and
            # finds the file where it is now, instead of this one until the listing expires (GH-3892)
            forget_listing_of_missing_file(file.url, settings, CacheExpiry.TWELVE_HOURS)
            log.warning(
                f"The file {file.url} that the file index lists is not on the server (404): its values are missing"
            )
    files = [file for file in files if isinstance(file.content, BytesIO)]
    # unpack the files
    return [_unpack_climate_derived_data(file) for file in files]


def _unpack_climate_derived_data(file: File) -> File:
    # handle gzipped single text files (e.g. *.txt.gz) which contain
    # the textfile with the same name minus the trailing .gz
    if file.filename and file.filename.lower().endswith(".txt.gz"):
        try:
            if isinstance(file.content, Exception):
                raise file.content
            file.content.seek(0)
            product_bytes = gunzip(file)
        except OSError as e:
            msg = f"The gzip archive of {file.filename} seems to be corrupted."
            raise BadZipFile(msg) from e
        if not product_bytes:
            msg = f"The gzip archive of {file.filename} holds nothing."
            raise BadZipFile(msg)
        _check_product(file, product_bytes)
        return File(
            url=file.url,
            content=BytesIO(product_bytes),
            status=file.status,
            # carried, not dropped: unpacking does not change where the bytes came from, and a
            # caller that finds the member corrupt is exactly who the flag is for
            from_cache=file.from_cache,
            last_modified=file.last_modified,
        )

    try:
        zfs = open_zip(file)
    except BadZipFile as e:
        msg = f"The archive of {file.filename} seems to be corrupted."
        raise BadZipFile(msg) from e
    product_file = zfs.glob("produkt*")
    if len(product_file) != 1:
        msg = f"The archive of {file.filename} does not hold a 'produkt' file."
        raise ProductFileNotFoundError(msg)
    product_bytes = zfs.open(product_file[0]).read()
    _check_product(file, product_bytes)
    # let's put this again in another file object
    return File(
        url=file.url,
        content=BytesIO(product_bytes),
        status=file.status,
        # carried, not dropped: unpacking does not change where the bytes came from, and a caller
        # that finds the member corrupt is exactly who the flag is for
        from_cache=file.from_cache,
        last_modified=file.last_modified,
    )


def _check_product(file: File, product_bytes: bytes) -> None:
    """Refuse a product that is none, with the copy of the file the cache holds dropped (GH-5363).

    Here, where the copy is at hand: the parser scans the file lazily, and its error for a file that is none comes
    too late to name the file.
    """
    with naming_unreadable_download(file):
        check_header(
            product_bytes,
            file.url,
            {"stations_id", "stationsindex"},
            {"mess_datum", "mess_datum_beginn", "datum", "monat"},
        )
