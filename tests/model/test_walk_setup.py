# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""What a provider does for one walk over the stations is done for every walk (GH-5454)."""

from __future__ import annotations

import importlib
import pkgutil
from typing import TYPE_CHECKING

import pytest

import wetterdienst.provider
from tests.model.statistics_stub import DAILY, at, serve_custom
from wetterdienst.model.values import TimeseriesValues
from wetterdienst.provider.dwd.observation import DwdObservationRequest
from wetterdienst.provider.dwd.observation.api import DwdObservationValues

if TYPE_CHECKING:
    from collections.abc import Callable

ID = "01048"


def _values_classes() -> list[type[TimeseriesValues]]:
    for module in pkgutil.walk_packages(wetterdienst.provider.__path__, "wetterdienst.provider."):
        importlib.import_module(module.name)
    found, left = [], [TimeseriesValues]
    while left:
        cls = left.pop()
        left.extend(cls.__subclasses__())
        if cls.__module__.startswith("wetterdienst."):
            found.append(cls)
    return found


def test_no_provider_overrides_query() -> None:
    """`statistics` does not go through `query`: what a walk needs belongs in the hooks `_walk` calls."""
    classes = _values_classes()
    assert len(classes) > 20
    assert [cls.__qualname__ for cls in classes if "query" in vars(cls)] == ["TimeseriesValues"]


@pytest.mark.parametrize(
    ("walk", "windowed"),
    [
        (lambda values: list(values.query()), True),
        (lambda values: values.all(), True),
        (lambda values: values.statistics("mean"), True),
        (lambda values: values.statistics("mean", by="year", reference="1991/2020"), True),
        (lambda values: values.statistics("mean", by="month", reference="1991/2020", normals=True), False),
    ],
    ids=["query", "all", "statistics", "reference", "normals"],
)
def test_every_walk_is_set_up_and_checked_once(
    monkeypatch: pytest.MonkeyPatch, walk: Callable[[TimeseriesValues], object], *, windowed: bool
) -> None:
    """The state is forgotten before and after, and the refusals are asked once, whoever walks."""
    serve_custom(monkeypatch, {ID: {at(2024, 7, day): 1.0 for day in range(1, 32)}})
    events: list[str] = []
    collect = DwdObservationValues._collect_station_parameter_or_dataset  # noqa: SLF001

    def collected(self: DwdObservationValues, *args: object, **kwargs: object) -> object:
        events.append("read")
        return collect(self, *args, **kwargs)

    monkeypatch.setattr(DwdObservationValues, "_collect_station_parameter_or_dataset", collected)
    monkeypatch.setattr(DwdObservationValues, "_forget_walk_state", lambda _: events.append("forget"))
    monkeypatch.setattr(DwdObservationValues, "_check_walk", lambda _: events.append("check"), raising=False)
    window = {"start": at(2024, 7, 1), "end": at(2024, 7, 31)} if windowed else {}
    request = DwdObservationRequest(parameters=DAILY, **window)

    walk(request.filter_by_station_id(ID).values())

    assert events[:2] == ["forget", "check"]
    assert events[-1] == "forget"
    assert (events.count("forget"), events.count("check")) == (2, 1)
    assert "read" in events
