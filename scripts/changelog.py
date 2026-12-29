# Copyright (C) 2018-2026, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Keep the unreleased changelog entries as one file per change, and put them together at a release (GH-5243).

    uv run poe changelog check                        # the entry files are well formed
    uv run poe changelog preview backend              # the section the next release would get
    uv run poe changelog release backend 0.212.0      # write it into CHANGELOG.md and delete the entry files
    uv run poe changelog pending backend              # fails if an entry is left, for the commit to be tagged

``app`` in place of ``backend`` does the same for the web app (CHANGELOG_APP.md). `changelog.d/README.md` says how an
entry file is named and written. Entries written directly under ``[Unreleased]`` are taken along, except a copy of
one that is in a file or in an earlier release, which a merge can leave behind.

Only the standard library is used, so that the check in CI needs no installed project.
"""

from __future__ import annotations

import argparse
import datetime as dt
import re
import sys
from pathlib import Path
from typing import NamedTuple

ROOT = Path(__file__).resolve().parent.parent
FRAGMENTS = "changelog.d"
#: the headings of a release, in the order the changelog lists them
CATEGORIES = ("Added", "Changed", "Deprecated", "Removed", "Fixed", "Security")


class Target(NamedTuple):
    """A changelog: its file and the prefix of its release tags."""

    file: str
    tag: str


TARGETS = {"backend": Target("CHANGELOG.md", "v"), "app": Target("CHANGELOG_APP.md", "app-v")}

FILE_NAME = re.compile(
    rf"(?P<issue>[1-9]\d*)\.(?P<category>{'|'.join(c.lower() for c in CATEGORIES)})(\.[a-z0-9-]+)?\.md"
)
REFERENCE = re.compile(r"\((GH-\d+(?:,\s+GH-\d+)*)\)$")
MAX_WIDTH = 100


class ChangelogError(Exception):
    """A changelog or an entry file that a release cannot be made from."""


class Fragment(NamedTuple):
    """One entry file."""

    path: Path
    issue: int
    category: str
    text: str


def _entries(text: str) -> list[str]:
    """Split the text under a heading into its `- ` entries."""
    return [entry.rstrip() for entry in re.split(r"(?m)^(?=- )", text) if entry.strip()]


def _normalised(entry: str) -> str:
    """Give an entry without its wrapping, to tell a copy of it."""
    return " ".join(entry.split())


def _entry_problems(text: str, issue: int) -> list[str]:
    """Say what is wrong with the content of an entry file."""
    lines = text.split("\n")
    if not lines[0].startswith("- "):
        return ["has to start with `- `"]
    problems = [
        f"line {number} is neither a `- ` entry nor indented by two spaces"
        for number, line in enumerate(lines, start=1)
        if line.strip() and not line.startswith(("- ", "  "))
    ]
    problems += [
        f"line {number} is longer than {MAX_WIDTH} columns"
        for number, line in enumerate(lines, start=1)
        if len(line) > MAX_WIDTH and "://" not in line
    ]
    problems += [
        f"the entry `{entry[:40].strip()}...` does not end with `(GH-####)`"
        for entry in _entries(text)
        if not REFERENCE.search(entry)
    ]
    if not problems and not re.search(rf"\bGH-{issue}\b", text):
        problems.append(f"does not cite GH-{issue}, the number in its name")
    return problems


def read_fragments(target: str, root: Path = ROOT) -> list[Fragment]:
    """Give the entry files of a changelog, by issue number, and refuse them all if one is malformed."""
    fragments = []
    problems = []
    folder = root / FRAGMENTS / target
    for path in sorted(folder.iterdir()) if folder.is_dir() else []:
        if path.name.startswith("."):
            continue
        name = f"{FRAGMENTS}/{target}/{path.name}"
        match = FILE_NAME.fullmatch(path.name)
        if match is None or not path.is_file():
            problems.append(f"{name}: the name is not `<issue>.<category>[.<words>].md`, see {FRAGMENTS}/README.md")
            continue
        issue = int(match["issue"])
        try:
            text = path.read_text(encoding="utf8").strip("\n").rstrip()
        except UnicodeDecodeError:
            problems.append(f"{name}: is not UTF-8")
            continue
        found = _entry_problems(text, issue)
        problems.extend(f"{name}: {problem}" for problem in found)
        if not found:
            fragments.append(Fragment(path, issue, match["category"].capitalize(), text))
    if problems:
        raise ChangelogError("\n".join(problems))
    return sorted(fragments, key=lambda fragment: (fragment.issue, fragment.path.name))


def check(root: Path = ROOT) -> None:
    """Refuse anything in the folder of the entry files that a release would not take up."""
    folder = root / FRAGMENTS
    problems = [
        f"{FRAGMENTS}/{path.name}: entry files go into one of {', '.join(TARGETS)}"
        for path in (sorted(folder.iterdir()) if folder.is_dir() else [])
        if not path.name.startswith(".") and path.name != "README.md" and not (path.name in TARGETS and path.is_dir())
    ]
    for target in TARGETS:
        try:
            read_fragments(target, root)
        except ChangelogError as error:
            problems.append(str(error))
    if problems:
        raise ChangelogError("\n".join(problems))


def _split_unreleased(changelog: str, file: str) -> tuple[str, str, str]:
    """Split a changelog into what stands before, under and after ``## [Unreleased]``."""
    match = re.search(r"(?ms)^## \[Unreleased\][ \t]*\n(.*?)(?=^## \[|^\[Unreleased\]: )", changelog)
    if match is None:
        msg = f"{file} has no `## [Unreleased]` section"
        raise ChangelogError(msg)
    return changelog[: match.start(1)], match.group(1), changelog[match.end(1) :]


def release_section(target: str, root: Path = ROOT) -> str:
    """Give the body of the next release: what stands under ``[Unreleased]`` and the entry files, by category."""
    file = TARGETS[target].file
    _, unreleased, released = _split_unreleased((root / file).read_text(encoding="utf8"), file)
    fragments = read_fragments(target, root)
    # a pull request from before the entry files can bring back, in a merge, an entry that has since been moved
    # into a file or released
    released = released.split("\n[Unreleased]: ")[0]
    taken = {
        _normalised(entry)
        for text in [fragment.text for fragment in fragments] + re.split(r"(?m)^##.*$", released)
        for entry in _entries(text)
    }
    entries: dict[str, list[str]] = {category: [] for category in CATEGORIES}
    # the text before the first heading, then each heading and its text
    head, *parts = re.split(r"(?m)^### (.*)$", unreleased)
    if head.strip():
        msg = f"{file}: text under `[Unreleased]` stands before the first `###` heading"
        raise ChangelogError(msg)
    for heading, body in zip(parts[::2], parts[1::2], strict=True):
        if heading.strip() not in entries:
            msg = f"{file}: `### {heading}` under `[Unreleased]` is not one of {', '.join(CATEGORIES)}"
            raise ChangelogError(msg)
        for entry in _entries(body.strip("\n")):
            if _normalised(entry) in taken:
                sys.stderr.write(f"{file}: left out a second copy of `{entry[:60]}...`\n")
            else:
                entries[heading.strip()].append(entry)
    for fragment in fragments:
        entries[fragment.category].append(fragment.text)
    return "\n\n".join(f"### {category}\n\n" + "\n".join(texts) for category, texts in entries.items() if texts)


def release(target: str, version: str, date: dt.date, root: Path = ROOT) -> None:
    """Write the section of a release into the changelog, move its compare links and delete the entry files."""
    file, tag = TARGETS[target]
    path = root / file
    changelog = path.read_text(encoding="utf8")
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        msg = f"`{version}` is not a version of the form X.Y.Z"
        raise ChangelogError(msg)
    link = re.search(rf"(?m)^\[Unreleased\]: (\S+/compare/){re.escape(tag)}(\d+\.\d+\.\d+)\.\.\.HEAD$", changelog)
    if link is None:
        msg = f"{file} has no `[Unreleased]: .../compare/{tag}X.Y.Z...HEAD` link"
        raise ChangelogError(msg)
    base, previous = link.groups()
    if tuple(map(int, version.split("."))) <= tuple(map(int, previous.split("."))):
        msg = f"{version} is not newer than {previous}, the last release in {file}"
        raise ChangelogError(msg)
    fragments = read_fragments(target, root)
    section = release_section(target, root)
    if not section:
        msg = f"nothing to release: no entry under `[Unreleased]` of {file} or in {FRAGMENTS}/{target}/"
        raise ChangelogError(msg)
    links = f"[Unreleased]: {base}{tag}{version}...HEAD\n[{version}]: {base}{tag}{previous}...{tag}{version}"
    changelog = changelog[: link.start()] + links + changelog[link.end() :]
    before, _, after = _split_unreleased(changelog, file)
    path.write_text(f"{before}\n## [{version}] - {date.isoformat()}\n\n{section}\n\n{after}", encoding="utf8")
    for fragment in fragments:
        fragment.path.unlink()


def pending(target: str, root: Path = ROOT) -> None:
    """Refuse a commit that is to be tagged while it holds entries its release section does not have.

    A change that lands while the release is prepared merges without a conflict, and its entry stays behind.
    """
    left = [f"{FRAGMENTS}/{target}/{fragment.path.name}" for fragment in read_fragments(target, root)]
    if release_section(target, root) and not left:
        left = [f"entries under `[Unreleased]` of {TARGETS[target].file}"]
    if left:
        msg = "\n".join(["not in the release section:", *left])
        raise ChangelogError(msg)


def main(argv: list[str] | None = None) -> int:
    """Run one of the commands of the module's docstring."""
    parser = argparse.ArgumentParser(description="One file per changelog entry, put together at a release.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check", help="the entry files are well formed")
    preview = commands.add_parser("preview", help="print the section the next release would get")
    preview.add_argument("target", choices=TARGETS)
    cut = commands.add_parser("release", help="write the release into the changelog and delete the entry files")
    cut.add_argument("target", choices=TARGETS)
    cut.add_argument("version", help="X.Y.Z, without the tag's prefix")
    cut.add_argument("--date", type=dt.date.fromisoformat, default=None, help="YYYY-MM-DD, today if not given")
    left = commands.add_parser("pending", help="fail if an entry is left, before a release is tagged")
    left.add_argument("target", choices=TARGETS)
    args = parser.parse_args(argv)
    try:
        if args.command == "check":
            check()
        elif args.command == "pending":
            pending(args.target)
        elif args.command == "preview":
            sys.stdout.write(release_section(args.target) + "\n")
        else:
            release(args.target, args.version, args.date or dt.datetime.now(tz=dt.UTC).date())
    except ChangelogError as error:
        sys.stderr.write(f"{error}\n")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
