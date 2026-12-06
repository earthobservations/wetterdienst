"""Write the Markdown of the generated directives of `docs/data/parameters.md` (GH-3419 prototype).

The Sphinx extension `docs/_ext/parameter_glossary.py` builds the glossary of the canonical parameters at build time.
This runs the very same code (its `run` builds MyST text, which Sphinx would parse into nodes; here the text is what
is taken) and turns the `{glossary}` block into Markdown headings, so that the two builds cannot say different things.

Run from the repository root, inside the sandbox that forbids the network, with the docs group installed:

    .venv/bin/python app/docs-proto/gen/directives.py
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "docs" / "_ext"))

import parameter_glossary as pg  # noqa: E402

OUT = ROOT / "app" / "docs-proto" / "generated"


def run_directive(cls: type) -> str:
    """Call a directive's `run` without Sphinx, and take the text it would have parsed."""
    directive = object.__new__(cls)
    directive.parse_text_to_nodes = lambda text: text  # type: ignore[method-assign]
    return directive.run()  # type: ignore[attr-defined,return-value]


def glossary_to_markdown(block: str) -> str:
    """Turn a MyST `{glossary}` block (term, then its definition indented by two) into a heading and paragraphs."""
    out: list[str] = []
    for line in block.splitlines():
        if line.startswith(("```", "~~~")):
            continue
        if line and not line.startswith(" "):
            out += ["", f"### {line}", ""]
        else:
            out.append(line[2:] if line.startswith("  ") else line)
    text = "\n".join(out)
    while "\n\n\n" in text:
        text = text.replace("\n\n\n", "\n\n")
    return text.strip() + "\n"


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "parameter-glossary.md").write_text(glossary_to_markdown(run_directive(pg.ParameterGlossaryDirective)))
    (OUT / "aggregation-definitions.md").write_text(
        pg.definitions_table("aggregation", pg.AGGREGATION_DEFINITIONS) + "\n",
    )
    (OUT / "timestamp-position-definitions.md").write_text(
        pg.definitions_table("timestamp_position", pg.TIMESTAMP_POSITION_DEFINITIONS) + "\n",
    )
    print(f"wrote {len(list(OUT.glob('*.md')))} files to {OUT}")


if __name__ == "__main__":
    main()
