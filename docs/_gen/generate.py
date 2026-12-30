# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Write the pages of the documentation that the code makes, as Markdown, for the app (GH-3419).

They are written here, by the functions of the modules beside it (``parameter_glossary_markdown``,
``provider_licenses_markdown``, ``mosmix_elements_markdown``, ...) and by griffe for the API reference (``api_reference.py``). Run from the repository root, with the ``docs`` group:

    uv run poe docs:generate

It writes (the default is ``.docs-generated/``, which the app reads and Git ignores; nothing generated is committed)::

    parameter-glossary.md   aggregation-definitions.md   timestamp-position-definitions.md
    mosmix-elements.md      provider-licenses.md        warning-codes.md
    api/<dotted path>.md    one file for each object a page asks for
    provider/<part>.md      one file for each part of a provider page that a page asks for
    manifest.json           what was written, for the check of the app's build

The names are those of the directives, which is how the app's converter finds the text a directive stands for. It imports the
provider metadata (no network) and reads the source with griffe (no import).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import TYPE_CHECKING

ROOT = Path(__file__).resolve().parents[2]
#: the modules of this folder are imported by name, which is how they import each other
sys.path.insert(0, str(Path(__file__).resolve().parent))

if TYPE_CHECKING:
    from collections.abc import Sequence

DEFAULT_OUT = ROOT / ".docs-generated"


def generate(out: Path = DEFAULT_OUT, *, docs: Path = ROOT / "docs", src: Path = ROOT / "src") -> dict[str, list[str]]:
    """Write every generated page to ``out`` (emptied of what an earlier run wrote); give what was written, by kind."""
    import mosmix_elements  # noqa: PLC0415
    import parameter_glossary  # noqa: PLC0415
    import provider_licenses  # noqa: PLC0415
    import provider_pages  # noqa: PLC0415
    import warning_codes_page  # noqa: PLC0415

    from api_reference import write_reference  # noqa: PLC0415

    out.mkdir(parents=True, exist_ok=True)
    for old in [*out.glob("*.md"), *(out / "api").glob("*.md")]:
        old.unlink()
    pages = {
        "parameter-glossary": parameter_glossary.parameter_glossary_markdown(),
        "aggregation-definitions": parameter_glossary.aggregation_definitions_markdown(),
        "timestamp-position-definitions": parameter_glossary.timestamp_position_definitions_markdown(),
        "mosmix-elements": mosmix_elements.mosmix_elements_markdown(),
        "provider-licenses": provider_licenses.provider_licenses_markdown(),
        "warning-codes": warning_codes_page.warning_codes_markdown(),
    }
    # a page that came out empty is a generator that broke quietly, which a build must not ship as a page of nothing
    empty = sorted(name for name, text in pages.items() if not text.strip())
    if empty:
        msg = f"generated pages are empty: {empty}"
        raise RuntimeError(msg)
    for name, text in pages.items():
        (out / f"{name}.md").write_text(text, encoding="utf8")
    objects = write_reference(docs, src, out / "api")
    if not objects:
        msg = f"no page of {docs} asks for an object of the API reference, so none was written"
        raise RuntimeError(msg)
    parts = provider_pages.write_provider_parts(docs, out / "provider")
    manifest = {"directives": sorted(pages), "api": objects, "provider": parts}
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf8")
    return manifest


def main(argv: Sequence[str] | None = None) -> int:
    """Write the generated pages; give the exit code."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n", maxsplit=1)[0])
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="where to write (default: .docs-generated)")
    args = parser.parse_args(argv)
    try:
        manifest = generate(args.out)
    except RuntimeError as error:
        print(f"docs/_gen/generate.py: {error}", file=sys.stderr)  # noqa: T201
        return 1
    print(f"wrote {len(manifest['directives'])} generated pages and {len(manifest['api'])} API objects to {args.out}")  # noqa: T201
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
