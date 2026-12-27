# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Say which ``{code-cell}`` blocks of the documentation have a recorded output (GH-5178).

``python -m tests.docs_outputs_report <file>`` reads the document of a recording (``test_docs_samples.py``) and writes
a summary in Markdown to standard output, and to the file of ``$GITHUB_STEP_SUMMARY`` where there is one. The release of
the app runs it after the recording. It never fails: where fewer than `_ENOUGH` of the cells have an output it prints a
warning of the workflow.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from tests.test_docs_samples import DOCS, NOT_RUN, _sample_files, _samples, cell_hash

#: below this part of the cells that print something, the summary warns
_ENOUGH = 0.8


def _expected() -> list[tuple[str, int, int, str]]:
    """Give page, place, line and hash of every cell that is run, as the recording numbers them."""
    expected = []
    for path in _sample_files():
        if not path.is_relative_to(DOCS):
            continue
        page = path.relative_to(DOCS).as_posix()
        # the place of a cell on its page counts every ``{code-cell}``, of any language
        for index, sample in enumerate(sample for sample in _samples(path) if sample.cell):
            run = not any(skipped == f"docs/{page}" and piece in sample.code for skipped, piece in NOT_RUN)
            if sample.kind == "python" and run:
                expected.append((page, index, sample.line, cell_hash(sample.code)))
    return expected


def _read(path: Path) -> dict[tuple[str, int], dict]:
    try:
        document = json.loads(path.read_text(encoding="utf8"))
        return {(page, cell["index"]): cell for page, cells in document["pages"].items() for cell in cells}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}


def report(path: Path) -> tuple[str, str | None]:
    """Give the summary of a recording in Markdown, and the warning it calls for."""
    recorded = _read(path)
    shown, silent, without = 0, 0, []
    for page, index, line, code_hash in _expected():
        cell = recorded.get((page, index))
        if cell is None:
            without.append((page, line, "not recorded"))
        elif cell.get("hash") != code_hash:
            without.append((page, line, "recorded for other code"))
        elif cell.get("error"):
            without.append((page, line, str(cell["error"])))
        elif not str(cell.get("output", "")).strip():
            silent += 1
        else:
            shown += 1
    printing = shown + len(without)
    lines = [
        "## Outputs of the documentation's code cells",
        "",
        f"{shown} of {printing} cells have an output, {len(without)} have none. Cells that print nothing: {silent}.",
    ]
    if without:
        lines += ["", "| Cell | Why it has no output |", "| --- | --- |"]
        for page, line, why in without:
            reason = " ".join(why.split()).replace("|", "\\|").replace("<", "&lt;")[:200]
            lines.append(f"| `docs/{page}:{line}` | {reason} |")
    warning = None
    if not printing or shown / printing < _ENOUGH:
        warning = f"Only {shown} of {printing} code cells of the documentation have a recorded output."
    return "\n".join(lines) + "\n", warning


def main(arguments: list[str]) -> None:
    """Write the summary of the recording named by the first argument."""
    summary, warning = report(Path(arguments[0]))
    print(summary)  # noqa: T201
    if target := os.environ.get("GITHUB_STEP_SUMMARY"):
        with Path(target).open("a", encoding="utf8") as file:
            file.write(summary)
    if warning:
        print(f"::warning title=Documentation outputs::{warning}")  # noqa: T201


if __name__ == "__main__":
    main(sys.argv[1:])
