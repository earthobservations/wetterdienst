# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Tests for the changelog.

The compare links at the foot of the changelog are maintained by hand and are easy to forget when
releasing -- a release that adds a dated section and leaves them alone reads as complete, while
the new version's heading links nowhere and `[Unreleased]` still compares against the version
before it. These tests tie the two halves of the file together.

The unreleased entries are files of `changelog.d/`, which `scripts/changelog.py` puts together at a release
(GH-5243); the second half of this module holds that.
"""

import datetime as dt
import importlib.util
import re
from itertools import pairwise
from pathlib import Path

import pytest

_SPEC = importlib.util.spec_from_file_location("changelog", Path(__file__).parent.parent / "scripts" / "changelog.py")
changelog = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(changelog)

CHANGELOG_FILE = Path(__file__).parent.parent / "CHANGELOG.md"
CHANGELOG = CHANGELOG_FILE.read_text(encoding="utf8")

VERSION_HEADINGS = re.findall(r"(?m)^## \[(\d+\.\d+\.\d+)\] - \d{4}-\d{2}-\d{2}$", CHANGELOG)
COMPARE_LINKS = dict(re.findall(r"(?m)^\[([^\]]+)\]: (\S+)$", CHANGELOG))


def test_every_released_version_has_a_compare_link() -> None:
    """Test that each dated section is a link to the diff it stands for."""
    assert VERSION_HEADINGS, "no dated sections in the changelog"
    linked = set(COMPARE_LINKS) - {"Unreleased"}

    assert set(VERSION_HEADINGS) == linked


def test_unreleased_compares_from_the_newest_version() -> None:
    """Test that `[Unreleased]` is the diff since the version most recently released.

    Left alone by a release it goes on describing the release before it as unreleased, and points
    at a range that has since been cut.
    """
    newest = VERSION_HEADINGS[0]

    assert COMPARE_LINKS["Unreleased"].endswith(f"/compare/v{newest}...HEAD")


def test_each_version_compares_against_the_one_before_it() -> None:
    """Test that the compare ranges form an unbroken chain down to the first release."""
    for newer, older in pairwise(VERSION_HEADINGS):
        assert COMPARE_LINKS[newer].endswith(f"/compare/v{older}...v{newer}"), newer
    # the first release has nothing to compare against and points at its own tag
    assert COMPARE_LINKS[VERSION_HEADINGS[-1]].endswith(f"/releases/tag/v{VERSION_HEADINGS[-1]}")


def _write(root: Path, name: str, text: str) -> Path:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf8")
    return path


SAMPLE = """# Changelog

## [Unreleased]

### Fixed

- written by hand (GH-3)

### Added

- added by hand
  on two lines (GH-4)

### Fixed

- a second heading of the same name (GH-5)

## [1.2.0] - 2026-01-01

### Fixed

- old (GH-1)

[Unreleased]: https://example.org/compare/app-v1.2.0...HEAD
[1.2.0]: https://example.org/releases/tag/app-v1.2.0
"""


@pytest.fixture
def repository(tmp_path: Path) -> Path:
    """Provide a repository with entries under `[Unreleased]` and in files."""
    _write(tmp_path, "CHANGELOG_APP.md", SAMPLE)
    _write(tmp_path, "changelog.d/README.md", "how\n")
    _write(tmp_path, "changelog.d/app/12.fixed.md", "- twelve (GH-12)\n")
    _write(tmp_path, "changelog.d/app/7.fixed.md", "- seven,\n  wrapped (GH-7, GH-8)\n")
    _write(tmp_path, "changelog.d/app/7.fixed.another.md", "- seven again (GH-7)\n")
    _write(tmp_path, "changelog.d/app/9.security.md", "- nine (GH-9)\n- nine more (GH-9)\n")
    return tmp_path


def test_the_entry_files_are_well_formed() -> None:
    """Test that a release can take up every file of `changelog.d/`."""
    changelog.check()


def test_release(repository: Path) -> None:
    """Test that a release takes the files and what was written by hand, and leaves an empty `[Unreleased]`."""
    with pytest.raises(changelog.ChangelogError, match=r"changelog\.d/app/12\.fixed\.md"):
        changelog.pending("app", root=repository)
    changelog.release("app", "1.3.0", dt.date(2026, 2, 3), root=repository)
    changelog.pending("app", root=repository)

    assert (
        (repository / "CHANGELOG_APP.md").read_text(encoding="utf8")
        == """# Changelog

## [Unreleased]

## [1.3.0] - 2026-02-03

### Added

- added by hand
  on two lines (GH-4)

### Fixed

- written by hand (GH-3)
- a second heading of the same name (GH-5)
- seven again (GH-7)
- seven,
  wrapped (GH-7, GH-8)
- twelve (GH-12)

### Security

- nine (GH-9)
- nine more (GH-9)

## [1.2.0] - 2026-01-01

### Fixed

- old (GH-1)

[Unreleased]: https://example.org/compare/app-v1.3.0...HEAD
[1.3.0]: https://example.org/compare/app-v1.2.0...app-v1.3.0
[1.2.0]: https://example.org/releases/tag/app-v1.2.0
"""
    )
    assert list((repository / "changelog.d" / "app").iterdir()) == []
    with pytest.raises(changelog.ChangelogError, match="nothing to release"):
        changelog.release("app", "1.4.0", dt.date(2026, 2, 4), root=repository)


def test_release_leaves_out_copies(repository: Path) -> None:
    """Test that an entry a merge brought back under `[Unreleased]` is not released a second time."""
    path = repository / "CHANGELOG_APP.md"
    copies = "- seven, wrapped\n  (GH-7, GH-8)\n- old (GH-1)\n- written by hand (GH-3)\n"
    path.write_text(SAMPLE.replace("- written by hand (GH-3)\n", copies), encoding="utf8")

    changelog.release("app", "1.3.0", dt.date(2026, 2, 3), root=repository)

    released = path.read_text(encoding="utf8")
    assert released.count("(GH-7, GH-8)") == 1
    assert released.count("- old (GH-1)") == 1
    assert released.count("- written by hand (GH-3)") == 1


def test_check_refuses_what_is_not_utf8(tmp_path: Path) -> None:
    """Test that a file in another encoding is named."""
    _write(tmp_path, "changelog.d/app/1.fixed.md", "").write_bytes(b"\xff")

    with pytest.raises(changelog.ChangelogError, match="is not UTF-8"):
        changelog.check(root=tmp_path)


def test_pending_tells_of_an_entry_written_by_hand(tmp_path: Path) -> None:
    """Test that an entry left under `[Unreleased]` stops a tag as a file does."""
    _write(tmp_path, "CHANGELOG_APP.md", SAMPLE)

    with pytest.raises(changelog.ChangelogError, match="entries under"):
        changelog.pending("app", root=tmp_path)


@pytest.mark.parametrize("version", ["1.2.0", "1.1.9", "v1.3.0", "1.3"])
def test_release_refuses_the_version(repository: Path, version: str) -> None:
    """Test that a version that is not a newer X.Y.Z changes nothing."""
    with pytest.raises(changelog.ChangelogError):
        changelog.release("app", version, dt.date(2026, 2, 3), root=repository)

    assert (repository / "CHANGELOG_APP.md").read_text(encoding="utf8") == SAMPLE
    assert len(list((repository / "changelog.d" / "app").iterdir())) == 4


@pytest.mark.parametrize(
    ("name", "text", "problem"),
    [
        ("app/fixed.md", "- x (GH-1)", "the name is not"),
        ("app/1.fix.md", "- x (GH-1)", "the name is not"),
        ("app/1.fixed.txt", "- x (GH-1)", "the name is not"),
        ("1.fixed.md", "- x (GH-1)", "go into one of"),
        ("frontend/1.fixed.md", "- x (GH-1)", "go into one of"),
        ("app/1.fixed.md", "", "has to start with"),
        ("app/1.fixed.md", "x (GH-1)", "has to start with"),
        ("app/1.fixed.md", "- x", "does not end with"),
        ("app/1.fixed.md", "- x\n- y (GH-1)", "does not end with"),
        ("app/1.fixed.md", "- x (GH-2)", "does not cite GH-1"),
        ("app/1.fixed.md", "- x (GH-1)\n\n### Added\n\n- y (GH-1)", "nor indented"),
        ("app/1.fixed.md", f"- {'x' * 100} (GH-1)", "longer than 100"),
    ],
)
def test_check_refuses(tmp_path: Path, name: str, text: str, problem: str) -> None:
    """Test that a file a release would drop or garble is refused."""
    _write(tmp_path, f"changelog.d/{name}", text)

    with pytest.raises(changelog.ChangelogError, match=problem):
        changelog.check(root=tmp_path)
