# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Write the API reference of the objects the pages name, as Markdown, with griffe (GH-3419).

griffe (the parser behind mkdocstrings) reads the source statically, as sphinx-autodoc2 did, so nothing is imported and the
build runs no code of the package. It parses the docstrings (Google sections, a few Sphinx fields), which autodoc2 left as
run-in text, and resolves every name of an annotation to the object it is, which is what the links of the output are made
of.

The objects are the ones the pages ask for: every ``{autodoc2-object} wetterdienst.x.Y`` block of a page under ``docs/``
(51 of them, today). The page is where the object is documented, so a name in a signature or a docstring that is another
object of the reference is a link to that page: ``docs:library/core.md#<anchor>``, which the app's converter resolves (and
holds to the headings that exist). The headings are the dotted path of the object in backticks (a name such as ``__init__`` is no emphasis then), which no other
heading of a page has, so the anchor is the path without its dots and the same wherever the object is.

Nothing here is committed: ``docs/_gen/generate.py`` writes ``<out>/api/<path>.md`` for each object.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

import griffe

if TYPE_CHECKING:
    from collections.abc import Iterable

#: a block of a page that asks for an object, with the options (MyST lines of `key = "value"`) it may carry
_DIRECTIVE = re.compile(r"^`{3,}\{autodoc2-object\}\s+(?P<path>[\w.]+)\s*$", re.MULTILINE)
#: Sphinx roles of a docstring (`:class:`~a.B``), which are links in the output where the object is on a page
_ROLE = re.compile(r":(?:py:)?(?:class|func|meth|mod|exc|attr|obj|data):`(~?)([^`]+)`")
#: the characters of a cell that Markdown would read as the end of a table cell
_CELL = re.compile(r"\s*\n\s*")


@dataclass(frozen=True)
class Requested:
    """An object a page asks for: where, and what."""

    page: str
    path: str


def requested_objects(docs: Path) -> list[Requested]:
    """Find every ``{autodoc2-object}`` of the pages under ``docs``, in the order of the files and of the pages."""
    found: list[Requested] = []
    for file in sorted(docs.rglob("*.md")):
        relative = file.relative_to(docs)
        if relative.parts[0].startswith("_"):
            continue
        found.extend(Requested(relative.as_posix(), match["path"]) for match in _DIRECTIVE.finditer(file.read_text("utf8")))
    return found


def anchor(path: str) -> str:
    """Give the id a heading of this text gets (rehype-slug): lower case, no dots, spaces to dashes."""
    return re.sub(r"[^\w -]", "", path.lower()).replace(" ", "-")


class Reference:
    """The objects of the reference, and how to write each of them."""

    def __init__(self, package: griffe.Module, requested: Iterable[Requested]) -> None:
        self.package = package
        self.requested = list(requested)
        #: the page of every object the reference documents (the first page that asks for it, or for what holds it)
        self.pages: dict[str, str] = {}
        for item in self.requested:
            self._collect(self.lookup(item.path), item.page)

    def lookup(self, path: str) -> griffe.Object:
        """Find an object by its dotted path."""
        name = path.removeprefix(f"{self.package.name}.")
        if path == self.package.name:
            return self.package
        try:
            return self.package[name]
        except KeyError as e:
            msg = f"{path} is no object of the package, which a page asks for"
            raise LookupError(msg) from e

    def _collect(self, obj: griffe.Object, page: str) -> None:
        self.pages.setdefault(obj.path, page)
        for member in self.members(obj):
            self._collect(member, page)

    @staticmethod
    def members(obj: griffe.Object) -> list[griffe.Object]:
        """List what is documented of an object: its own public members, in source order, no re-exports."""
        found = []
        for name, member in obj.members.items():
            if member.is_alias or (name.startswith("_") and name != "__init__"):
                continue
            if member.kind.value == "module" and obj.kind.value == "module":
                continue
            if member.kind.value == "attribute" and not member.docstring and obj.kind.value == "module":
                continue
            found.append(member)
        return found

    def link(self, path: str, text: str) -> str:
        """Link an object of the reference by its page and its anchor, or write the name as code."""
        page = self.pages.get(path)
        return f"[`{text}`](docs:{page}#{anchor(path)})" if page else f"`{text}`"

    def expression(self, expression: object) -> str:
        """Write an annotation as text, each name that the reference documents a link, ``|`` escaped for a table cell."""
        if expression is None:
            return ""
        if isinstance(expression, str):
            return expression.replace("|", "\\|")
        out = []
        for token in expression.iterate(flat=True):  # ty: ignore[unresolved-attribute]
            if isinstance(token, str):
                out.append(token)
            else:
                out.append(self.link(token.canonical_path, token.name) if token.canonical_path in self.pages else token.name)
        return "".join(out).replace("|", "\\|")

    def prose(self, text: str) -> str:
        """Write a docstring's Sphinx roles (``:class:`~a.B```) as a link or a code span; the rest is Markdown already."""

        def role(match: re.Match[str]) -> str:
            tilde, target = match.groups()
            shown = target.rsplit(".", 1)[-1] if tilde else target
            return self.link(target, shown)

        return _ROLE.sub(role, text)

    @staticmethod
    def signature(function: griffe.Function) -> str:
        """Write the signature of a function, on one line where it fits in 100 characters."""
        parts = []
        for parameter in function.parameters:
            piece = parameter.name
            if parameter.kind.value == "var-positional":
                piece = f"*{piece}"
            elif parameter.kind.value == "var-keyword":
                piece = f"**{piece}"
            if parameter.annotation is not None:
                piece += f": {parameter.annotation}"
            if parameter.default is not None:
                piece += f" = {parameter.default}"
            parts.append(piece)
        returns = f" -> {function.returns}" if function.returns is not None else ""
        one = f"{function.name}({', '.join(parts)}){returns}"
        if len(one) <= 100:
            return one
        return f"{function.name}(\n    " + ",\n    ".join(parts) + f"\n){returns}"

    def _cell(self, text: str) -> str:
        """Write a description as the content of a table cell: one line, the bars escaped."""
        return _CELL.sub(" ", self.prose(text)).replace("|", "\\|")

    def docstring(self, obj: griffe.Object) -> list[str]:
        """Write the docstring of an object: its text, then a table for each of its sections."""
        if not obj.docstring:
            return []
        out: list[str] = []
        tables: dict[str, list[list[str]]] = {}
        for section in obj.docstring.parse("auto"):
            kind = section.kind.value
            if kind == "text":
                out += [self.prose(section.value.strip()), ""]
            elif kind in {"parameters", "attributes"}:
                tables[kind.capitalize()] = [
                    [f"`{item.name}`", self.expression(item.annotation), self._cell(item.description or "")]
                    for item in section.value
                ]
            elif kind in {"returns", "yields", "raises"}:
                tables[kind.capitalize()] = [
                    [self.expression(item.annotation), self._cell(item.description or "")] for item in section.value
                ]
        for title, rows in tables.items():
            if not rows:
                continue
            header = ["name", "type", "description"] if len(rows[0]) == 3 else ["type", "description"]  # noqa: PLR2004
            out += [f"**{title}**", "", f"| {' | '.join(header)} |", f"| {' | '.join('---' for _ in header)} |"]
            out += [f"| {' | '.join(row)} |" for row in rows]
            out.append("")
        return out

    def render(self, obj: griffe.Object, level: int = 2) -> list[str]:
        """Write an object and its members as Markdown: a heading of its dotted path at ``level``, then what it is."""
        kind = obj.kind.value
        # the path is code: `__init__` in a heading is strong text ("init") otherwise, and the anchor is the same either way
        out = [f"{'#' * min(level, 6)} `{obj.path}`", ""]
        if kind == "module":
            out += ["*module*", ""]
        elif kind == "class":
            bases = ", ".join(self.expression(base) for base in obj.bases) if obj.bases else ""
            out += [f"*class*{f' ({bases})' if bases else ''}", ""]
        elif kind == "function":
            out += ["```python", self.signature(obj), "```", ""]  # ty: ignore[invalid-argument-type]
        elif kind == "attribute":
            annotation = f": {obj.annotation}" if obj.annotation is not None else ""  # ty: ignore[unresolved-attribute]
            value = f" = {obj.value}" if obj.value is not None and len(str(obj.value)) < 80 else ""  # noqa: PLR2004 # ty: ignore[unresolved-attribute]
            out += ["```python", f"{obj.name}{annotation}{value}", "```", ""]
        out += self.docstring(obj)
        for member in self.members(obj):
            out += self.render(member, level + 1)
        return out

    def markdown(self, path: str) -> str:
        """Write one object of the reference, headings from level 2 (the page that includes it shifts them)."""
        return "\n".join(self.render(self.lookup(path))).rstrip() + "\n"


def load(src: Path, package: str = "wetterdienst") -> griffe.Module:
    """Read the package statically from ``src``, its docstrings parsed as Google or Sphinx, whichever each is."""
    return griffe.load(package, search_paths=[str(src)], docstring_parser="auto", resolve_aliases=False)


def write_reference(docs: Path, src: Path, out: Path) -> list[str]:
    """Write ``<out>/<path>.md`` for every object the pages under ``docs`` ask for; give the paths written."""
    requested = requested_objects(docs)
    reference = Reference(load(src), requested)
    out.mkdir(parents=True, exist_ok=True)
    written: list[str] = []
    for item in requested:
        if item.path in written:
            continue
        (out / f"{item.path}.md").write_text(reference.markdown(item.path), encoding="utf8")
        written.append(item.path)
    return written
