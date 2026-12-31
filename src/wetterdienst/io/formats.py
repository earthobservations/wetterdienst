# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The formats of `to_format`, each with the arguments it takes (GH-3449).

One list for `ExportMixin.to_format`, for the `_to_image` of the results and for the surfaces that name the
formats (the command line's choices, the `format` of the REST API and the MCP tools), which
`tests/test_export_formats.py` holds to it. A format a surface offers that is not here, or one here that a surface
and `docs/usage/export.md` leave out, fails that test.

`parquet` is bytes, not text, and the values result's alone (GH-4781). `compact` is the text of
`wetterdienst.io.compact`; only the results that have `to_compact` render it, so `to_format` of
the others refuses it as an unknown format (`ExportMixin._FORMATS_NOT_RENDERED`), and no surface offers it where its
result is not one of them.

`ndjson` is the rows of a result, one JSON object a line. The REST API and the command line put a `metadata` head and an
`end` line round it and stream it, which stays theirs and is no part of this format.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

from wetterdienst.exceptions import UnknownFormatError

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence


@dataclass(frozen=True)
class Format:
    """A format `to_format` renders: its name, what renders it and the arguments that render takes."""

    name: str
    #: `data` is the data itself, as text or as a file (`binary`), `chart` a rendered figure (`to_image`)
    kind: Literal["data", "chart"]
    #: the method of the result that renders it, `to_image` for a chart
    method: str
    #: the arguments some result's method takes, which `to_format` gives it where the one it is called on takes them:
    #: `to_json` takes `with_stations` of a values result and not of a stations result
    takes: frozenset[str]
    #: rendered to an image by vl-convert, which is every chart but `html`: the size of what it renders is checked, and
    #: the `plotting` extra is needed to draw it
    image: bool = False
    #: a file as bytes and not a text: the command line, which prints what it renders, does not offer it (it writes
    #: the file with `--target`), and no MCP tool, which carries text, does
    binary: bool = False


#: the media type the REST API answers a compact text with, and an MCP tool carries it as (GH-4445); the text is UTF-8
COMPACT_MEDIA_TYPE = "text/vnd.wetterdienst.compact"

_IMAGE_ARGUMENTS = frozenset({"width", "height", "scale", "max_side", "max_points"})

#: the formats of `to_format`, in the order the surfaces list them
FORMATS: dict[str, Format] = {
    format_.name: format_
    for format_ in (
        Format("json", "data", "to_json", frozenset({"with_metadata", "with_stations", "indent"})),
        Format("geojson", "data", "to_geojson", frozenset({"with_metadata", "indent"})),
        # `to_csv` passes its keywords to polars, and `to_format` gives it none
        Format("csv", "data", "to_csv", frozenset()),
        # the rows and nothing else: the head and end lines of a stream are the surface's
        Format("ndjson", "data", "to_ndjson", frozenset()),
        # a text of a header and tables, a fraction of the JSON for an assistant to read: the values result's (GH-4445)
        Format("compact", "data", "to_compact", frozenset({"with_metadata"})),
        # a Parquet file of the frame, with the metadata block in its key-value metadata: the values result's (GH-4781)
        Format("parquet", "data", "to_parquet", frozenset({"with_metadata"}), binary=True),
        Format("html", "chart", "to_image", _IMAGE_ARGUMENTS),
        *(Format(name, "chart", "to_image", _IMAGE_ARGUMENTS, image=True) for name in ("png", "jpg", "svg", "pdf")),
    )
}

#: the chart formats that are drawn as an image: the page (`html`) is not
IMAGE_FORMATS: tuple[str, ...] = tuple(name for name, format_ in FORMATS.items() if format_.image)

#: every argument some format takes: the ones `to_format` accepts
ARGUMENTS: frozenset[str] = frozenset().union(*(format_.takes for format_ in FORMATS.values()))


#: the media type of a Parquet file, as its registration with IANA has it
PARQUET_MEDIA_TYPE = "application/vnd.apache.parquet"

#: the formats that are bytes of a file and no text
BINARY_FORMATS: tuple[str, ...] = tuple(name for name, format_ in FORMATS.items() if format_.binary)


def names_of(kind: Literal["data", "chart"]) -> tuple[str, ...]:
    """Give the names of the formats of a kind, in the order they are listed in."""
    return tuple(name for name, format_ in FORMATS.items() if kind == format_.kind)


def is_image(fmt: str) -> bool:
    """Tell whether a chart format is drawn as an image (not the html page): the registry says, not a list of names."""
    format_ = FORMATS.get(fmt)
    return format_ is not None and format_.image


def find_format(fmt: str, only: Sequence[str] | None = None) -> Format:
    """Find the format a caller names, in any case.

    Args:
        fmt: The name the caller gave.
        only: The names a result renders, where it renders some of the formats and not all (the alerts, a history):
            the others are unknown to it, and the error lists these.

    Raises:
        UnknownFormatError: Nothing here renders it, or the result renders only some and it is not among them.

    """
    name = fmt.lower()
    supported = tuple(FORMATS) if only is None else tuple(only)
    if name not in FORMATS or name not in supported:
        raise UnknownFormatError(fmt, supported)
    return FORMATS[name]


def refuse_unknown_arguments(kwargs: Iterable[str], also: Iterable[str] = ()) -> None:
    """Refuse an argument that no format takes, listing the ones that are.

    An argument that some other format takes is not refused: `to_format` takes one set of arguments for every format
    and gives each the ones it takes.

    Args:
        kwargs: The names the caller gave.
        also: The names a result's own method takes besides those of the formats (the `sections` of a history).

    Raises:
        TypeError: An argument that is the name of none.

    """
    arguments = ARGUMENTS | frozenset(also)
    unknown = sorted(set(kwargs) - arguments)
    if unknown:
        names = ", ".join(repr(name) for name in unknown)
        noun = "arguments" if len(unknown) > 1 else "argument"
        msg = f"to_format() got an unexpected keyword {noun} {names}; the formats take {', '.join(sorted(arguments))}"
        raise TypeError(msg)
