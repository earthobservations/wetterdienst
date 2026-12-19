# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Fixtures for the provider tests: the timestamp column and the physical range of the values (GH-2615)."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any

import polars as pl
import pytest

from tests.provider import frames
from tests.provider.physical_ranges import describe, out_of_range
from tests.provider.timestamps import LIBRARY_BUILT_START, library_built_problem, timestamp_problem
from wetterdienst.model import result as results
from wetterdienst.model.request import TimeseriesRequest
from wetterdienst.model.unit import UnitConverter
from wetterdienst.model.values import TimeseriesValues

if TYPE_CHECKING:
    from collections.abc import Generator, Sequence

    from wetterdienst.model.metadata import DatasetModel, ParameterModel

# Columns a request's `_all()` still carries although `all()` drops them, by request class. Fixing the reader is the
# better answer; an entry is for a column that was there before the check was, and each is a to-do of its own.
INTERMEDIATE_STATION_COLUMNS: dict[str, frozenset[str]] = {}

_RESULT_CLASSES = (results.ValuesResult, results.InterpolatedValuesResult, results.SummarizedValuesResult)

# what a write run of the frame snapshot (`uv run poe frames:snapshot`) has recorded so far: the frames of each test
_WRITTEN: dict[str, dict[str, Any]] = {"values": {}, "stations": {}, "schemas": {}}


def pytest_configure(config: pytest.Config) -> None:  # noqa: ARG001
    """Refuse a write run of the frame snapshot in a worker: each would write the file with its own tests alone."""
    if frames.writing() and os.environ.get("PYTEST_XDIST_WORKER"):
        pytest.exit(f"{frames.WRITE} writes the whole snapshot, so it runs in one process: pass `-n0`", returncode=4)


def pytest_sessionfinish(session: pytest.Session) -> None:
    """Write the frame snapshot, if this run was asked to and every test of it passed."""
    if not frames.writing() or os.environ.get("PYTEST_XDIST_WORKER") or not _WRITTEN["values"]:
        return
    if session.testsfailed:
        sys.stderr.write("the frame snapshot is not written: a test failed\n")
        return
    frames.write(_WRITTEN["values"], _WRITTEN["stations"], _WRITTEN["schemas"])
    sys.stderr.write(f"wrote {frames.SNAPSHOT}\n")


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(item: pytest.Item, call: pytest.CallInfo[None]) -> Generator[None, Any, Any]:  # noqa: ARG001
    """Keep each phase's report on the test, for the fixture that decides at teardown whether the test passed."""
    report = yield
    setattr(item, f"report_{report.when}", report)
    return report


@pytest.fixture(autouse=True)
def _timestamp_column_is_utc_microseconds(monkeypatch: pytest.MonkeyPatch) -> None:
    """Hold the frame of every values result a test builds to one type of ``timestamp`` column.

    The provider tests are where the providers' offline fixtures live -- a canned response served in
    place of the upstream, parsed by the provider's own code -- and each of them ends in a result
    frame. Checking the column here, on construction, applies the one rule to every fixture present
    and to any added later without the author having to remember it, and names the test that built
    the frame. Remote tests are held to it too.

    A provider that stamps in local time or in nanoseconds has to convert in its own parser. Nothing
    downstream does: the values frame takes the column as it finds it, so a provider that hands back
    anything else leaks it to the caller.
    """
    for cls in _RESULT_CLASSES:
        monkeypatch.setattr(cls, "__init__", _checked_init(cls.__init__))


@pytest.fixture(autouse=True)
def station_column_findings() -> Generator[list[str]]:
    """Fail a test whose provider builds a station column its ``_base_columns`` leave out, and hand over what was found.

    `TimeseriesRequest.all()` keeps the columns in `_base_columns` and drops the rest without a word, so a reader that
    builds a column the request does not declare (WSV's river kilometre, GHCN's WMO number) loses it silently, and so
    does one that leaves a raw column of its source in the frame. Checking the frame `_all()` gives on every call that
    a provider test makes applies the rule to every fixture present and to any added later, and names the request
    class. Remote tests are held to it too. A column a reader keeps on purpose and drops itself is listed in
    `INTERMEDIATE_STATION_COLUMNS`, with its reason.

    It is collected and raised at teardown, because a provider may swallow what `all()` raises. A test that shows
    what the check finds on purpose asks for the list, which is the live one, asserts on it and clears it.
    """
    found: list[str] = []
    all_ = TimeseriesRequest.all

    def checked(self: TimeseriesRequest) -> Any:  # noqa: ANN401
        built = self._all

        def checked_all() -> pl.LazyFrame:
            frame = built()
            name = type(self).__name__
            undeclared = [
                column
                for column in frame.collect_schema().names()
                if column not in self._base_columns
                and column not in INTERMEDIATE_STATION_COLUMNS.get(name, frozenset())
            ]
            if undeclared:
                found.append(f"{name} builds {undeclared} but declares no such station column")
            return frame

        # the request is a plain dataclass, so the instance takes the wrapper in place of the method, for this call
        # only: a wrapper left on it would nest on the next call and be copied along with the request
        previous = self.__dict__.get("_all")
        self._all = checked_all  # ty: ignore[invalid-assignment]
        try:
            return all_(self)
        finally:
            if previous is None:
                del self.__dict__["_all"]
            else:
                self._all = previous  # ty: ignore[invalid-assignment]

    # patched by hand rather than through `monkeypatch`, which a test may undo as a whole
    TimeseriesRequest.all = checked  # ty: ignore[invalid-assignment]
    try:
        yield found
    finally:
        TimeseriesRequest.all = all_  # ty: ignore[invalid-assignment]
    if found:
        pytest.fail(
            "a station column that the reader builds and `all()` drops, because the request's `_base_columns` do not "
            f"list it (add it there, or drop it in the reader): {' | '.join(sorted(set(found)))}",
            pytrace=False,
        )


@pytest.fixture(autouse=True)
def recorded_frames(request: pytest.FixtureRequest) -> Generator[None]:
    """Record the frames the core produces in an offline test, and hold them to the snapshot (GH-2627).

    See `tests/provider/frames.py`. The values are taken where `_process_dataset` returns them and the stations where
    `TimeseriesRequest.all` does, which is after the shaping the core does and the providers do too: what is to move
    from the providers into the core must leave them as they are. A test marked `remote` is not recorded. The
    comparison is made when the test ends, and only for a test that passed, so that the failure that is the cause is
    not buried under the one it makes.
    """
    if request.node.get_closest_marker("remote"):
        yield
        return
    recorder = frames.Recorder()
    process_dataset = TimeseriesValues._process_dataset  # noqa: SLF001
    all_stations = TimeseriesRequest.all

    def recording_process_dataset(
        self: TimeseriesValues,
        station_id: str,
        dataset: DatasetModel,
        parameters: Sequence[ParameterModel],
    ) -> pl.DataFrame:
        df = process_dataset(self, station_id, dataset, parameters)
        recorder.record("values", f"{type(self).__name__} {dataset.resolution.name}/{dataset.name}", df)
        return df

    def recording_all(self: TimeseriesRequest) -> Any:  # noqa: ANN401
        result = all_stations(self)
        recorder.record("stations", type(self).__name__, result.df)
        return result

    # patched by hand rather than through `monkeypatch`, which a test may undo as a whole
    TimeseriesValues._process_dataset = recording_process_dataset  # noqa: SLF001
    TimeseriesRequest.all = recording_all  # ty: ignore[invalid-assignment]
    try:
        yield
    finally:
        TimeseriesValues._process_dataset = process_dataset  # noqa: SLF001
        TimeseriesRequest.all = all_stations  # ty: ignore[invalid-assignment]
    passed = all(
        getattr(getattr(request.node, f"report_{phase}", None), "passed", False) for phase in ("setup", "call")
    )
    if not passed or recorder.empty():
        return
    if frames.writing():
        for kind in ("values", "stations"):
            if getattr(recorder, kind):
                _WRITTEN[kind][request.node.nodeid] = getattr(recorder, kind)
        _WRITTEN["schemas"].update(recorder.schemas)
        return
    found = frames.compare(request.node.nodeid, recorder)
    if found:
        pytest.fail(
            "the frames of this test are not those of `tests/provider/frames.snapshot.json`; if the change is "
            "intended, regenerate it with `uv run poe frames:snapshot` and read the diff: " + " | ".join(found),
            pytrace=False,
        )


def _checked_init(init: Any) -> Any:  # noqa: ANN401
    def checked(self: Any, *args: Any, **kwargs: Any) -> None:  # noqa: ANN401
        init(self, *args, **kwargs)
        problem = timestamp_problem(self.df)
        assert problem is None, f"{type(self).__name__}: {problem}"

    return checked


# the unit each unit type is returned in unless the caller asks for another
_DEFAULT_TARGETS = {unit_type: unit.name for unit_type, unit in UnitConverter().targets.items()}


@pytest.fixture(autouse=True)
def physical_range_findings(request: pytest.FixtureRequest) -> Generator[list[str]]:
    """Fail a test whose provider returned a value that no parameter can have, and hand over what was found.

    The check is made on the frame that `TimeseriesValues._process_dataset` gives for a station and a dataset, after
    the unit conversion and before the result is shaped, so it sees the values in the unit a caller is handed them
    in. The window of the request is cut after it, though a reader may have cut it already, so a sentinel outside the
    window can fail a test. A test that calls `_collect_station_parameter_or_dataset` directly never reaches it. It
    is collected and raised at teardown rather than on the spot, because several providers degrade on a bare
    `except Exception` and a raise there would be swallowed.

    The values of a unit type that is converted to another unit than the default one are left alone, and so is a frame
    that is not converted at all: they are not in the unit the ranges are written in. A remote test is left alone as
    well, unless `WD_CHECK_RANGES_REMOTE` is set to `1`: what a real source answers with changes, and a leak the
    offline fixtures pin (`value_stubs.py`) would turn the remote tests red until the provider is fixed. A test marked
    `synthetic_values` serves numbers that are no readings and is left alone too.

    A test that shows what a provider does with a value out of range on purpose asks for the list, which is the live
    one, asserts on it and clears it.
    """
    found: list[str] = []
    skipped = request.node.get_closest_marker("synthetic_values") or (
        request.node.get_closest_marker("remote")
        and os.environ.get("WD_CHECK_RANGES_REMOTE", "").lower() not in {"1", "true", "yes"}
    )
    if skipped:
        yield found
        return
    process_dataset = TimeseriesValues._process_dataset  # noqa: SLF001

    def checked(
        self: TimeseriesValues,
        station_id: str,
        dataset: DatasetModel,
        parameters: Sequence[ParameterModel],
    ) -> pl.DataFrame:
        df = process_dataset(self, station_id, dataset, parameters)
        options = self._sr.options
        if df.is_empty() or not options.convert_units:
            return df
        # the column holds the source's own name for the parameter, in the case the provider wrote it in; those
        # converted to units of the caller's choosing are not in the unit the ranges are written in
        names = {
            parameter.name_original.lower(): parameter.name
            for parameter in dataset.parameters
            if options.unit_targets.get(parameter.unit_type, _DEFAULT_TARGETS[parameter.unit_type])
            == _DEFAULT_TARGETS[parameter.unit_type]
        }
        if not names:
            return df
        resolution = dataset.resolution.name
        df_checked = df.filter(pl.col("parameter").str.to_lowercase().is_in(list(names)))
        outside = out_of_range(df_checked, names, resolution)
        if not outside.is_empty():
            provider = type(self).__module__.removeprefix("wetterdienst.provider.")
            found.append(f"{provider} {resolution}/{dataset.name}: {describe(outside, names, resolution=resolution)}")
        return df

    # patched by hand rather than through `monkeypatch`, which a test may undo as a whole
    TimeseriesValues._process_dataset = checked  # noqa: SLF001
    try:
        yield found
    finally:
        TimeseriesValues._process_dataset = process_dataset  # noqa: SLF001
    if found:
        pytest.fail(
            "a value outside the physical range of its parameter, which is what a missing-value sentinel that "
            f"reached the output looks like: {' | '.join(found)}",
            pytrace=False,
        )


@pytest.fixture(autouse=True)
def library_built_stamps() -> Generator[list[str]]:
    """Fail a test whose reader stamps a dataset that is declared `start` on the library's word at another moment.

    A dataset whose provider states nothing about its stamp but whose reader builds it as the first day of the month
    or year, or of a phenology phase's reference year, is declared `timestamp_position: start` on that ground alone
    (`LIBRARY_BUILT_START`, GH-3134). This holds the claim to the frame the reader builds, in every test that builds
    one, remote ones included. It is collected and raised at teardown, because a provider may swallow what a raise
    in its reader would be, and a test that shows what the check finds on purpose asks for the list and clears it.
    """
    found: list[str] = []
    process_dataset = TimeseriesValues._process_dataset  # noqa: SLF001

    def checked(
        self: TimeseriesValues,
        station_id: str,
        dataset: DatasetModel,
        parameters: Sequence[ParameterModel],
    ) -> pl.DataFrame:
        df = process_dataset(self, station_id, dataset, parameters)
        # "wetterdienst.provider.<provider>.<network>.<module>"
        provider, network = type(self).__module__.split(".")[2:4]
        resolution = dataset.resolution.name
        entry = LIBRARY_BUILT_START.get((provider, network, resolution))
        if entry is not None and (entry[0] is None or dataset.name in entry[0]):
            problem = library_built_problem(df, resolution)
            if problem:
                found.append(f"{provider}/{network} {resolution}/{dataset.name}: {problem}")
        return df

    # patched by hand rather than through `monkeypatch`, which a test may undo as a whole
    TimeseriesValues._process_dataset = checked  # noqa: SLF001
    try:
        yield found
    finally:
        TimeseriesValues._process_dataset = process_dataset  # noqa: SLF001
    if found:
        pytest.fail(
            "a stamp that is not the first moment of its period, in a dataset whose `timestamp_position` is `start` "
            f"because the library builds it so: {' | '.join(sorted(set(found)))}",
            pytrace=False,
        )


@pytest.fixture
def collect_engines(monkeypatch: pytest.MonkeyPatch) -> dict[str, list[str | None]]:
    """Record the engine each `LazyFrame.collect()` of the library names, by the module that calls it (GH-2781).

    polars 2 collects with the streaming engine unless told otherwise, and the plans the library pins to the in-memory
    one are those it measured slower on streaming (GH-2570, GH-2781). A result cannot tell the engines apart, so the
    test asks the call. The key is the path below ``src/wetterdienst/``, the value the engine of each call in the
    order it was made, None where the call names none. A call made from a file of polars itself is left out.
    """
    seen: dict[str, list[str | None]] = {}
    collect = pl.LazyFrame.collect

    def spy(self: pl.LazyFrame, *args: Any, **kwargs: Any) -> Any:  # noqa: ANN401
        caller = Path(sys._getframe(1).f_code.co_filename).as_posix()  # noqa: SLF001
        _, found, module = caller.rpartition("/src/wetterdienst/")
        if found:
            engine = kwargs.get("engine")
            seen.setdefault(module, []).append(None if engine is None else str(engine))
        return collect(self, *args, **kwargs)

    monkeypatch.setattr(pl.LazyFrame, "collect", spy)
    return seen
