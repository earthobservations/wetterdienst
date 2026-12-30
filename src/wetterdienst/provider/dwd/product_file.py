# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Refuse what arrives as a data file of DWD and is none (GH-5363)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from wetterdienst.util.network import _UnreadableBodyError, _without_url_secrets

if TYPE_CHECKING:
    from collections.abc import Collection


def check_header(content: bytes, url: str, *required: Collection[str]) -> None:
    """Raise a `DownloadError` unless the header names a column of each of the `required` sets.

    The header is the first line that is not empty, as polars reads it: a line of blanks is one. A file that is empty,
    an error page or cut within its header would else fail in polars, at times only where the frame is collected, with
    an error that names neither the source nor the file. Only the header is looked at, not the rows: a file with a
    header and no rows is one without readings. The names are compared lowercased, without blanks and quotes; a header
    that has columns that are not known here passes. A line without its end is a header cut short.
    """
    start = 0
    names = set()
    while (end := content.find(b"\n", start)) >= 0:
        line = content[start:end]
        if line.rstrip(b"\r"):
            names = {name.strip().strip('"').strip().lower() for name in line.decode("latin-1").split(";")}
            break
        start = end + 1
    if any(names.isdisjoint(columns) for columns in required):
        raise _UnreadableBodyError(_without_url_secrets(url), "what arrived is no data file")
