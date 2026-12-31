# Copyright (C) 2018-2026, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""For the live tests of FMI's values: FMI at times answers "no observations" for a period it has them for (GH-5423).

A test records what FMI answered (`record_answers`) and, before it looks at the values, hands them over with the frame
(`skip_if_fmi_answers_empty`). Where the frame has rows nothing happens. Where it is empty the test is skipped only if
FMI's answers are lists without observations and so is its answer for another period of the same station; anything else
fails it.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

import pytest

from wetterdienst import Settings
from wetterdienst.metadata.cache import CacheExpiry
from wetterdienst.provider.fmi.observation import api
from wetterdienst.provider.fmi.observation.parser import is_feature_collection
from wetterdienst.util.network import File, download_file
from wetterdienst.util.xml import parse_xml

if TYPE_CHECKING:
    import polars as pl


def record_answers(monkeypatch: pytest.MonkeyPatch) -> list[File]:
    """Keep every answer the provider gets for observations, in the order of the requests."""
    answers: list[File] = []
    download = api.download_file

    def recording(**kwargs: object) -> File:
        file = download(**kwargs)
        if "observations" in str(kwargs["url"]):
            answers.append(file)
        return file

    monkeypatch.setattr(api, "download_file", recording)
    return answers


def _is_list_without_observations(file: File) -> bool:
    """Tell FMI's "no observations" from an error, a failed request and readings the parser did not read."""
    if file.status != 200 or isinstance(file.content, Exception):
        return False
    body = file.content.getvalue()
    if not is_feature_collection(body) or b"ExceptionReport" in body:
        return False
    return parse_xml(body).get("numberReturned") == "0"


def _another_period(url: str) -> str:
    """Give the request for the same days a year earlier: another URL, so FMI's cache does not answer it."""
    other = re.sub(r"(starttime|endtime)=(\d{4})", lambda m: f"{m[1]}={int(m[2]) - 1}", url)
    assert other != url, url
    return other


def skip_if_fmi_answers_empty(values: pl.DataFrame, answers: list[File]) -> None:
    """Skip a live test that got no values because FMI answers none for another period either."""
    if not values.is_empty():
        return
    assert answers, "no values and FMI was not asked"
    for file in answers:
        if not _is_list_without_observations(file):
            pytest.fail(f"no values, and this is no list without observations: {file.url} {file.status}")
    settings = Settings()
    other = download_file(
        url=_another_period(answers[0].url),
        cache_dir=settings.cache_dir,
        ttl=CacheExpiry.NO_CACHE,
        client_kwargs=settings.fsspec_client_kwargs,
        cache_disable=True,
        use_certifi=settings.use_certifi,
    )
    if _is_list_without_observations(other):
        pytest.skip("FMI answers without observations for this period and for the one a year earlier (GH-5423)")
    pytest.fail(
        f"no values, but FMI's answer for another period is not without observations: {other.url} {other.status}"
    )
