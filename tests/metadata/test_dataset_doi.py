# Copyright (C) 2018-2026, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The DOIs of the datasets: in the `metadata` block, in compact text and on the licence page (GH-4802)."""

import re
from pathlib import Path

import pytest

from tests.provider import value_stubs
from wetterdienst.api import Wetterdienst
from wetterdienst.io.compact import header_of
from wetterdienst.io.file_metadata import metadata_block
from wetterdienst.model.result import describe_provider
from wetterdienst.model.values import TimeseriesValues
from wetterdienst.provider.geosphere.observation import GeosphereObservationRequest
from wetterdienst.provider.noaa.ghcn import NoaaGhcnRequest

STANDALONE = {("dwd", "radar"), ("dwd", "alerts"), ("dwd", "storm_cells"), ("dwd", "kostra")}
LICENSES = Path(__file__).parents[2] / "docs" / "data" / "provider" / "licenses.md"


def _declared() -> dict[tuple[str, str], str]:
    """Give every dataset of the registry that has a DOI, as (network, dataset) and DOI."""
    declared = {}
    for provider, networks in Wetterdienst.registry.items():
        for network in networks:
            metadata = getattr(
                Wetterdienst.resolve(provider, network) if (provider, network) not in STANDALONE else None,
                "metadata",
                None,
            )
            for resolution in metadata or ():
                for dataset in resolution:
                    if dataset.doi:
                        declared[(f"{provider}/{network}", f"{resolution.name}/{dataset.name}")] = dataset.doi
    return declared


def test_the_licence_page_lists_every_doi_and_no_other() -> None:
    """The table of the page is what the metadata declares."""
    table = LICENSES.read_text(encoding="utf-8").split("<!-- dataset-dois -->")[1].split("<!-- /dataset-dois -->")[0]
    row = r"^\| `([\w/]+)` `([\w/]+)` \| \[(\S+?)\]\(https://doi\.org/(\S+?)\) \|$"
    rows = re.findall(row, table, re.MULTILINE)
    assert all(text == target for _, _, text, target in rows)
    assert {(network, dataset): doi for network, dataset, doi, _ in rows} == _declared()


@pytest.mark.parametrize(
    ("request_class", "parameters", "expected"),
    [
        (
            NoaaGhcnRequest,
            [("daily", "data", "temperature_air_max_2m"), ("daily", "data", "temperature_air_min_2m")],
            [{"resolution": "daily", "dataset": "data", "doi": "10.7289/V5D21VHZ"}],
        ),
        (
            GeosphereObservationRequest,
            [("daily", "data"), ("hourly", "data")],
            [
                {"resolution": "daily", "dataset": "data", "doi": "10.60669/gs6w-jd70"},
                {"resolution": "hourly", "dataset": "data", "doi": "10.60669/9bdm-yq93"},
            ],
        ),
    ],
)
def test_the_block_names_the_doi_of_each_dataset_asked_for_once(
    request_class: type, parameters: list, expected: list
) -> None:
    """Each dataset asked for is named once, whatever number of its parameters is asked."""
    request = request_class(parameters=parameters)
    block = describe_provider(request.metadata, datasets=[parameter.dataset for parameter in request.parameters])

    assert block["provider"]["dataset_dois"] == expected


def test_the_block_has_no_key_where_no_dataset_has_a_doi() -> None:
    """Most datasets have none: the block is as it was."""
    assert "dataset_dois" not in describe_provider(NoaaGhcnRequest.metadata)["provider"]


def test_compact_text_has_one_cite_line() -> None:
    """The DOIs are one line of the header, after the credit line."""
    request = GeosphereObservationRequest(parameters=[("daily", "data"), ("hourly", "data")])
    block = describe_provider(request.metadata, datasets=[parameter.dataset for parameter in request.parameters])
    lines = header_of(
        {
            **block,
            "request": {"provider": "geosphere", "network": "observation"},
            "retrieved_at": "2027-01-02T00:00:00Z",
            "warnings": [],
        }
    )

    assert [key for key, _ in lines].index("cite") == [key for key, _ in lines].index("attribution") + 1
    assert dict(lines)["cite"] == "doi:10.60669/gs6w-jd70 (daily/data), doi:10.60669/9bdm-yq93 (hourly/data)"


def test_the_block_of_statistics_names_the_doi_too(monkeypatch: pytest.MonkeyPatch) -> None:
    """`statistics` builds its block itself, not through the values' one."""
    held: list[TimeseriesValues] = []
    read_all = TimeseriesValues.all

    def hold(values: TimeseriesValues) -> object:
        held.append(values)
        return read_all(values)

    monkeypatch.setattr(TimeseriesValues, "all", hold)
    value_stubs._geosphere_daily(monkeypatch)  # noqa: SLF001
    block = metadata_block(held[0].statistics(aggregate="mean"), heavy=False)

    assert [entry["doi"] for entry in block["provider"]["dataset_dois"]] == ["10.60669/gs6w-jd70"]
