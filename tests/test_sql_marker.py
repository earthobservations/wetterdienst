# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Tests for the `sql` marker: skipped without DuckDB, a failure while the frame snapshot is written (GH-4651)."""

from __future__ import annotations

import importlib.util
from types import SimpleNamespace

import pytest

from tests import conftest
from tests.provider import frames


def _item(*, marked: bool) -> pytest.Item:
    return SimpleNamespace(get_closest_marker=lambda name: object() if marked and name == "sql" else None)  # ty: ignore[invalid-return-type]


@pytest.fixture
def without_duckdb(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make DuckDB look not installed, whether it is or not (it is never imported here)."""
    find_spec = importlib.util.find_spec
    monkeypatch.setattr(importlib.util, "find_spec", lambda name, *a: None if name == "duckdb" else find_spec(name, *a))


@pytest.mark.usefixtures("without_duckdb")
def test_a_sql_test_is_skipped_without_duckdb(monkeypatch: pytest.MonkeyPatch) -> None:
    """Test that the hook skips a test marked `sql` where DuckDB is not installed."""
    monkeypatch.delenv(frames.WRITE, raising=False)
    with pytest.raises(pytest.skip.Exception, match="needs duckdb"):
        conftest.pytest_runtest_setup(_item(marked=True))


@pytest.mark.usefixtures("without_duckdb")
def test_a_test_without_the_marker_is_left_alone(monkeypatch: pytest.MonkeyPatch) -> None:
    """Test that the hook does nothing to a test that is not marked `sql`, written snapshot or not."""
    for value in (None, "1"):
        if value is None:
            monkeypatch.delenv(frames.WRITE, raising=False)
        else:
            monkeypatch.setenv(frames.WRITE, value)
        conftest.pytest_runtest_setup(_item(marked=False))


@pytest.mark.usefixtures("without_duckdb")
def test_a_sql_test_fails_while_the_frame_snapshot_is_written(monkeypatch: pytest.MonkeyPatch) -> None:
    """Test that a skip would drop the frames of the test from the snapshot, so the hook fails it and says why."""
    monkeypatch.setenv(frames.WRITE, "1")
    with pytest.raises(pytest.fail.Exception, match="writing the frame snapshot needs the `sql` extra"):
        conftest.pytest_runtest_setup(_item(marked=True))
