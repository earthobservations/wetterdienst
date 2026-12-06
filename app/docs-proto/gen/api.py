"""Write the API reference of a module or a class as Markdown, with griffe (GH-3419 prototype).

griffe (the parser behind mkdocstrings) reads the source statically, as sphinx-autodoc2 does, and nothing is imported,
so the build runs no code of the package. It parses the docstrings (Google sections here, a few Sphinx fields), which
autodoc2 leaves as run-in text, and it resolves every name of an annotation to the object it is, which is what the
cross-references of the output are made of.

    uv run --no-project --with griffe==2.4.1 python app/docs-proto/gen/api.py [object ...]

writes `app/docs-proto/generated/api/<object>.md` for each object given (the 12 of `docs/library/core.md` where none
is). The headings are the dotted path of the object, which no other heading of a page has, so that the anchor of an
object is the same on every page that has it and a link into the reference is `#<path without dots>`.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import griffe

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "app" / "docs-proto" / "generated" / "api"

# the objects `docs/library/core.md` names
CORE = [
    "wetterdienst.core.interpolate",
    "wetterdienst.core.station_search",
    "wetterdienst.model.request",
    "wetterdienst.model.values",
    "wetterdienst.model.result",
    "wetterdienst.model.metadata",
    "wetterdienst.io.export",
    "wetterdienst.io.charts",
    "wetterdienst.settings",
    "wetterdienst.options",
    "wetterdienst.util.geo",
    "wetterdienst.util.network",
]

ROLE = re.compile(r":(?:py:)?(?:class|func|meth|mod|exc|attr|obj|data):`(~?)([^`]+)`")


def anchor(path: str) -> str:
    """The id a heading of this text gets (rehype-slug): lower case, no dots, spaces to dashes."""
    return re.sub(r"[^\w -]", "", path.lower()).replace(" ", "-")


class Page:
    def __init__(self, package: griffe.Module) -> None:
        self.package = package
        self.known: set[str] = set()

    def collect(self, obj: griffe.Object) -> None:
        """Every object the page documents, so that a name that is one becomes a link."""
        self.known.add(obj.path)
        for member in self.members(obj):
            self.collect(member)

    @staticmethod
    def members(obj: griffe.Object) -> list[griffe.Object]:
        """What is documented of an object: its own public members, in source order, no aliases (re-exports)."""
        found = []
        for name, member in obj.members.items():
            if member.is_alias or name.startswith("_") and name != "__init__":
                continue
            if member.kind.value == "module" and obj.kind.value == "module":
                continue
            if member.kind.value == "attribute" and not member.docstring and obj.kind.value == "module":
                continue
            found.append(member)
        return found

    def link(self, path: str, text: str) -> str:
        return f"[`{text}`](#{anchor(path)})" if path in self.known else f"`{text}`"

    def expr(self, expression: object) -> str:
        """An annotation as text, each name that the page documents a link, `|` escaped for a table cell."""
        if expression is None:
            return ""
        if isinstance(expression, str):
            return expression
        out = []
        for token in expression.iterate(flat=True):
            if isinstance(token, str):
                out.append(token)
            else:
                out.append(self.link(token.canonical_path, token.name) if token.canonical_path in self.known else token.name)
        return "".join(out).replace("|", "\\|")

    def prose(self, text: str) -> str:
        """Sphinx roles of a docstring (`:class:`~a.B``) as a link or a code span; the rest is Markdown already."""

        def role(match: re.Match[str]) -> str:
            tilde, target = match.groups()
            shown = target.rsplit(".", 1)[-1] if tilde else target
            return self.link(target, shown)

        return ROLE.sub(role, text)

    def signature(self, func: griffe.Function) -> str:
        parts = []
        for parameter in func.parameters:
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
        returns = f" -> {func.returns}" if func.returns is not None else ""
        one = f"{func.name}({', '.join(parts)}){returns}"
        if len(one) <= 100:
            return one
        return f"{func.name}(\n    " + ",\n    ".join(parts) + f"\n){returns}"

    def docstring(self, obj: griffe.Object, level: int) -> list[str]:
        if not obj.docstring:
            return []
        out: list[str] = []
        rows: dict[str, list[list[str]]] = {}
        for section in obj.docstring.parse("auto"):
            kind = section.kind.value
            if kind == "text":
                out += [self.prose(section.value.strip()), ""]
            elif kind == "parameters":
                rows["Parameters"] = [[f"`{p.name}`", self.expr(p.annotation), self.prose(p.description or "")] for p in section.value]
            elif kind == "attributes":
                rows["Attributes"] = [[f"`{p.name}`", self.expr(p.annotation), self.prose(p.description or "")] for p in section.value]
            elif kind == "returns":
                rows["Returns"] = [[self.expr(p.annotation), self.prose(p.description or "")] for p in section.value]
            elif kind == "yields":
                rows["Yields"] = [[self.expr(p.annotation), self.prose(p.description or "")] for p in section.value]
            elif kind == "raises":
                rows["Raises"] = [[self.expr(p.annotation), self.prose(p.description or "")] for p in section.value]
        for title, table in rows.items():
            width = len(table[0]) if table else 0
            header = {"Parameters": ["name", "type", "description"], "Attributes": ["name", "type", "description"]}.get(title, ["type", "description"])
            out += [f"**{title}**", "", f"| {' | '.join(header[:width])} |", f"| {' | '.join('---' for _ in range(width))} |"]
            for row in table:
                out.append("| " + " | ".join(cell.replace("\n", " ").replace("|", "\\|") if i != 1 or width < 3 else cell.replace("\n", " ") for i, cell in enumerate(row)) + " |")
            out.append("")
        return out

    def render(self, obj: griffe.Object, level: int = 2) -> list[str]:
        kind = obj.kind.value
        heading = "#" * min(level, 6)
        out = [f"{heading} {obj.path}", ""]
        if kind == "module":
            out += [f"*module*", ""]
        elif kind == "class":
            bases = ", ".join(self.expr(b) for b in obj.bases) if obj.bases else ""
            out += [f"*class*{' (' + bases + ')' if bases else ''}", ""]
        elif kind == "function":
            out += ["```python", self.signature(obj), "```", ""]
        elif kind == "attribute":
            annotation = f": {obj.annotation}" if obj.annotation is not None else ""
            value = f" = {obj.value}" if obj.value is not None and len(str(obj.value)) < 80 else ""
            out += ["```python", f"{obj.name}{annotation}{value}", "```", ""]
        out += self.docstring(obj, level)
        for member in self.members(obj):
            out += self.render(member, level + 1)
        return out


def main(paths: list[str]) -> None:
    package = griffe.load("wetterdienst", search_paths=[str(ROOT / "src")], docstring_parser="auto", resolve_aliases=False)
    OUT.mkdir(parents=True, exist_ok=True)
    page = Page(package)
    objects = [package[path.removeprefix("wetterdienst.")] if path != "wetterdienst" else package for path in paths]
    for obj in objects:
        page.collect(obj)
    for path, obj in zip(paths, objects, strict=True):
        text = "\n".join(page.render(obj)).rstrip() + "\n"
        (OUT / f"{path}.md").write_text(text)
        print(f"{path}: {len(text):,} characters")


if __name__ == "__main__":
    main(sys.argv[1:] or CORE)
