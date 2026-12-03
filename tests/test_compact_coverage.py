# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The compact format of `coverage` (GH-4513): what its writer makes of the answer, read back by a reader of its own.

`tests/compact_reader.coverage` is written from the grammar of `docs/usage/compact.md`. The answer of every timeseries
network of the registry, whole and a resolution at a time, is written and read back, and the JSON it stands for comes
out of the text field by field, so that every name a call copies out of the answer (`<resolution>/<dataset>/<name>`) is
one the text has; random answers with hostile text in every free field come back as they went in, and no text of the
answer makes a line of the format that is not one. A cut answer (`fit_coverage` with the measure of the compact text)
is whole datasets, with its note as the warning of the header.
"""

from __future__ import annotations

import copy
import json
import random
from typing import Any

import pytest

from tests.compact_reader import FormatError, coverage, parse
from tests.test_compact import NASTY, structural
from wetterdienst import Wetterdienst
from wetterdienst.io import compact
from wetterdienst.io.formats import COMPACT_MEDIA_TYPE
from wetterdienst.ui.budget import ANSWER_BUDGET, compact_coverage_measure, coverage_size, fit_coverage
from wetterdienst.ui.core import resolve_network
from wetterdienst.ui.mcp import structured_size

NETWORKS = sorted(
    (provider, network)
    for provider, networks in Wetterdienst.registry.items()
    for network in networks
    if not Wetterdienst.is_standalone(provider, network)
)
#: the networks whose datasets do not all have the extent of the network
NARROWER_DATASETS = [("dwd", "dmo"), ("dwd", "mosmix")]


def _discover(provider: str, network: str, **filters: str | list[str]) -> dict[str, Any]:
    return resolve_network(provider, network).discover(**filters)  # ty: ignore[unresolved-attribute]


def _round_trip(cov: dict[str, Any], network: str = "p/n", note: str | None = None) -> tuple[str, dict[str, Any]]:
    """Write a coverage as compact text and read it back."""
    text = compact.coverage_text(cov, network=network, note=note)
    return text, coverage(parse(text))


def _names(cov: dict[str, Any]) -> list[str]:
    """Give every parameter as a call writes it: `<resolution>/<dataset>/<name>`."""
    return [
        f"{resolution}/{dataset}/{parameter['name']}"
        for resolution, body in cov.items()
        for dataset, held in body["datasets"].items()
        for parameter in held["parameters"]
    ]


def _json_size(cov: dict[str, Any]) -> int:
    return coverage_size(cov)


def _compact_size(text: str) -> int:
    return structured_size(COMPACT_MEDIA_TYPE, text, {})


# --- the registry: every network, every field ---------------------------------------------------------------------


@pytest.mark.parametrize(("provider", "network"), NETWORKS)
def test_the_reader_recovers_every_json_field_of_every_network(provider: str, network: str) -> None:
    """The whole coverage of a network: every resolution, dataset, parameter and key of the JSON is read back."""
    cov = _discover(provider, network)

    text, read = _round_trip(cov, f"{provider}/{network}")

    assert read["coverage"] == cov
    assert read["network"] == f"{provider}/{network}"
    assert read["note"] is None
    assert read["rows"] == sum(len(d["parameters"]) for b in cov.values() for d in b["datasets"].values())
    assert read["counts"] == {
        "resolutions": len(cov),
        "datasets": sum(len(b["datasets"]) for b in cov.values()),
        "parameters": read["rows"],
    }
    assert text.splitlines() == text.split("\n")[:-1]


@pytest.mark.parametrize(("provider", "network"), NETWORKS)
def test_every_name_a_call_copies_out_of_the_answer_is_in_it_as_written(provider: str, network: str) -> None:
    """The lesson of `stations`: a name a model copies must be whole in the text, not left to a guess.

    Read as a model reads it, with no code of ours: the heading is `dataset <resolution>/<dataset>`, the name the first
    cell of a row. What it writes from them is what the JSON lists, as `parameters` takes it.
    """
    cov = _discover(provider, network)
    text = compact.coverage_text(cov, network=f"{provider}/{network}")

    written: list[str] = []
    heading = ""
    for line in text.split("\n"):
        if line.startswith("## dataset "):
            heading = line.removeprefix("## dataset ")
            continue
        if line == "" or line.startswith("#"):
            if line == "" or line.startswith("# end"):
                heading = ""
            continue
        if heading and not line.startswith("name,"):
            written.append(f"{heading}/{line.split(',', 1)[0]}")
    # a name with a comma or a quote is a JSON string in the cell, which a model reads as the text it is
    assert written == [f"{h}/{n}" for h, n in (name.rsplit("/", 1) for name in _names(cov))]


@pytest.mark.parametrize(("provider", "network"), NETWORKS)
def test_a_resolution_at_a_time_is_read_back_too(provider: str, network: str) -> None:
    """The filter of the tool (`resolutions=`) gives a coverage of one resolution: its text is the JSON of it."""
    for resolution in _discover(provider, network):
        cov = _discover(provider, network, resolutions=resolution)

        _, read = _round_trip(cov)

        assert read["coverage"] == cov


@pytest.mark.parametrize(("provider", "network"), NETWORKS)
def test_the_text_is_less_than_the_json_of_a_network(provider: str, network: str) -> None:
    """The text is under 85 % of the JSON, as the client receives each (the JSON as the budget counts it).

    A network of a few parameters is too small for that: its header (what the network is, its counts, how a name is
    written) is a third of the text, and the text may not be more than the header's 200 characters over the JSON.
    """
    cov = _discover(provider, network)
    text = compact.coverage_text(cov, network=f"{provider}/{network}")

    size = _json_size(cov)
    assert _compact_size(text) < (0.85 * size if size > 5_000 else size + 200)


# --- the grammar ---------------------------------------------------------------------------------------------------


def test_the_answer_is_the_first_line_a_header_and_a_table_for_each_dataset() -> None:
    """The header keys in order, then one `dataset <resolution>/<dataset>` table for each dataset, the end line."""
    cov = _discover("dwd", "observation", resolutions="daily")

    text, read = _round_trip(cov, "dwd/observation")

    parsed = parse(text)
    assert text.split("\n")[0] == "# wetterdienst-compact/1 coverage"
    assert [key for key, _ in parsed.header] == ["network", "counts", "names", "extent", "warnings"]
    assert parsed.get("network") == "dwd/observation"
    assert parsed.get("warnings") == "none"
    assert [t.heading for t in parsed.tables] == [f"dataset daily/{name}" for name in cov["daily"]["datasets"]]
    assert text.endswith(f"\n\n# end rows={read['rows']}\n")
    assert read["names"] == compact.COVERAGE_NAMES_NOTE


def test_an_extent_every_dataset_shares_is_said_once_in_the_header() -> None:
    """The extent of a national network is one header line, not a line for each of its datasets."""
    cov = _discover("dwd", "observation")

    text, _ = _round_trip(cov)

    parsed = parse(text)
    assert parsed.get("extent") is not None
    assert all(table.attribute("extent") is None for table in parsed.tables)
    assert text.count("scope=") == 1


@pytest.mark.parametrize(("provider", "network"), NARROWER_DATASETS)
def test_where_the_extents_differ_every_table_has_its_own_and_the_header_none(provider: str, network: str) -> None:
    """A dataset narrower than its network says so in its table: the reader needs no default."""
    cov = _discover(provider, network)
    assert len({json.dumps(d["extent"]) for b in cov.values() for d in b["datasets"].values()}) > 1

    text, read = _round_trip(cov)

    parsed = parse(text)
    assert parsed.get("extent") is None
    assert all(table.attribute("extent") is not None for table in parsed.tables)
    assert read["coverage"] == cov


def test_a_value_every_row_shares_is_an_attribute_and_a_column_that_is_null_is_left_out() -> None:
    """As for `stations`: `# column: value` under the heading, no column of nothing, an empty cell for a gap."""
    cov = _discover("noaa", "ghcn", resolutions="daily")
    held = cov["daily"]["datasets"]["data"]
    assert any("unit_source" in p for p in held["parameters"])
    assert not all("unit_source" in p for p in held["parameters"])

    text, read = _round_trip(cov)

    table = parse(text).table("dataset daily/data")
    # `timestamp_position` is null for each parameter: no column, no attribute; `unit_source` is some parameters' only
    assert "timestamp_position" not in table.columns
    assert table.attribute("timestamp_position") is None
    assert "unit_source" in table.columns
    assert read["coverage"] == cov
    one = {
        "d": {
            "description": None,
            "extent": held["extent"],
            "parameters": [{**p, "unit": "kelvin", "aggregation": "mean"} for p in held["parameters"][:3]],
        }
    }
    shared, back = _round_trip({"daily": {"description": None, "datasets": one}})
    table = parse(shared).table("dataset daily/d")
    assert table.attribute("unit") == "kelvin"
    assert table.attribute("aggregation") == "mean"
    assert "unit" not in table.columns
    assert back["coverage"]["daily"]["datasets"] == one


def test_a_dataset_of_one_parameter_has_no_attribute_but_what_it_has_of_its_own() -> None:
    """A single row would be said twice as an attribute and as a cell: it is the cell alone."""
    cov = _discover("noaa", "ghcn", resolutions="daily")
    held = cov["daily"]["datasets"]["data"]
    one = {"daily": {"description": None, "datasets": {"data": {**held, "parameters": held["parameters"][:1]}}}}

    text, read = _round_trip(one)

    table = parse(text).table("dataset daily/data")
    assert [key for key, _ in table.attributes] == ["about"]
    assert read["coverage"] == one


def test_the_description_of_a_dataset_is_an_attribute_called_about_and_a_parameter_keeps_its_column() -> None:
    """Both are `description` in the JSON; in the text they cannot meet, so a lifted column is not the dataset's."""
    cov = _discover("dwd", "observation", resolutions="daily", datasets="climate_summary")
    held = cov["daily"]["datasets"]["climate_summary"]
    same = {**held, "parameters": [{**p, "description": "the same"} for p in held["parameters"]]}
    cov = {"daily": {"description": None, "datasets": {"climate_summary": same}}}

    text, read = _round_trip(cov)

    table = parse(text).table("dataset daily/climate_summary")
    assert table.attribute("about") == held["description"]
    assert table.attribute("description") == "the same"
    assert read["coverage"] == cov


def test_the_lead_times_of_a_dmo_parameter_are_in_a_column_only_where_some_parameter_has_them() -> None:
    """`lead_times` is a key of a dwd/dmo parameter alone: a cell of `short|long`, empty for a parameter without."""
    cov = _discover("dwd", "dmo")
    assert any("lead_times" in p for b in cov.values() for d in b["datasets"].values() for p in d["parameters"])

    text, read = _round_trip(cov)

    assert "lead_times" in text
    assert read["coverage"] == cov


def test_a_resolution_with_a_description_says_it_in_a_line_of_the_header() -> None:
    """The first resolution may carry text (the JSON's cut note): in the text it is `# resolution: <name>: <text>`."""
    cov = _discover("dwd", "observation", resolutions="daily", datasets="climate_summary")
    cov["daily"]["description"] = "Daily data: for stations"

    text, read = _round_trip(cov)

    assert parse(text).get("resolution") == "daily: Daily data: for stations"
    assert read["coverage"] == cov


def test_a_resolution_that_has_no_datasets_has_no_description_line_either() -> None:
    """A cut that leaves a resolution none leaves no line of its description: its text is of no table of the answer."""
    cov = _discover("dwd", "observation", resolutions="daily", datasets="climate_summary")
    cov["daily"]["description"] = "kept"
    left = {"daily": cov["daily"], "hourly": {"description": "gone with its datasets", "datasets": {}}}

    text, read = _round_trip(left)

    assert [value for key, value in parse(text).header if key == "resolution"] == ["daily: kept"]
    assert "gone with its datasets" not in text
    assert read["coverage"]["daily"]["description"] == "kept"


def test_a_resolution_that_has_no_datasets_has_nothing_to_write_and_is_not_counted() -> None:
    """A cut that leaves a resolution none: no table, and the counts are those of what the text holds."""
    cov = _discover("dwd", "observation", resolutions="daily", datasets="climate_summary")
    left = {"daily": cov["daily"], "hourly": {"description": None, "datasets": {}}}

    text, read = _round_trip(left)

    assert read["counts"]["resolutions"] == 1
    assert list(read["coverage"]) == ["daily"]
    assert [t.heading for t in parse(text).tables] == ["dataset daily/climate_summary"]


def test_a_cut_is_a_warning_of_the_header_and_no_text_of_a_description() -> None:
    """The note of a cut answer is the line `# warning answer-truncated: ...`, in place of `# warnings: none`."""
    cov = _discover("dwd", "observation", resolutions="daily", datasets="climate_summary")

    text, read = _round_trip(cov, note="The answer was cut to stay within 40,000 characters: x")

    parsed = parse(text)
    assert parsed.get("warnings") is None
    assert parsed.warnings() == [("answer-truncated", "The answer was cut to stay within 40,000 characters: x")]
    assert read["note"] == "The answer was cut to stay within 40,000 characters: x"
    assert read["coverage"] == cov


def test_the_reader_refuses_what_a_writer_must_never_make() -> None:
    """A table of another kind, a dataset twice, a cut told beside `warnings: none`, an answer of another tool."""
    cov = _discover("dwd", "observation", resolutions="daily", datasets="climate_summary")
    text = compact.coverage_text(cov, network="dwd/observation")

    with pytest.raises(FormatError, match="no dataset"):
        coverage(parse(text.replace("## dataset daily/", "## station daily/")))
    table = text.split("\n\n")[1]
    with pytest.raises(FormatError, match="twice"):
        coverage(parse(text.replace(f"\n\n{table}", f"\n\n{table}\n\n{table}")))
    with pytest.raises(FormatError, match="not beside"):
        coverage(parse(text.replace("# warnings: none", "# warnings: none\n# warning answer-truncated: x")))
    with pytest.raises(FormatError, match="not an answer of coverage"):
        coverage(parse(text.replace("compact/1 coverage", "compact/1 values")))


# --- the cut --------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("provider", "network"),
    [("dwd", "observation"), ("dwd", "phenology"), ("noaa", "ghcn"), ("dwd", "mosmix"), ("dwd", "dmo")],
)
def test_a_cut_answer_is_inside_the_budget_as_a_client_receives_it_and_keeps_whole_datasets(
    provider: str, network: str
) -> None:
    """The budget counts `{"result": text}`: a network over it is cut to whole datasets with the note in the header."""
    name = f"{provider}/{network}"
    cov = _discover(provider, network)

    cut, note = fit_coverage(cov, measure=compact_coverage_measure(name))

    text = compact.coverage_text(cut, network=name, note=note)
    assert _compact_size(text) <= ANSWER_BUDGET
    read = coverage(parse(text))
    assert read["note"] == note
    # what the cut keeps of a dataset is the dataset as it is, or a first part of its parameters if one dataset alone is
    # over the budget; the resolutions and datasets are those of the network in its order
    whole = {(r, d): held for r, b in cov.items() for d, held in b["datasets"].items()}
    kept = [(r, d, held) for r, b in read["coverage"].items() for d, held in b["datasets"].items()]
    assert [(r, d) for r, d, _ in kept] == list(whole)[: len(kept)]
    for resolution, dataset, held in kept[:-1]:
        assert [p["name"] for p in held["parameters"]] == [p["name"] for p in whole[resolution, dataset]["parameters"]]
    # the text of the cut is the cut, but for a resolution the cut left no dataset, which has nothing to write
    assert read["coverage"] == {r: body for r, body in cut.items() if body["datasets"]}


def test_the_text_keeps_the_descriptions_where_the_json_of_the_same_network_has_to_leave_them_out() -> None:
    """noaa/ghcn: the JSON is 58,000 characters, over the budget, so the tool leaves descriptions out; the text fits."""
    cov = _discover("noaa", "ghcn")
    assert _json_size(cov) > ANSWER_BUDGET

    cut, note = fit_coverage(cov, measure=compact_coverage_measure("noaa/ghcn"))
    as_json, _ = fit_coverage(cov)

    assert note is None
    assert cut == cov
    assert all(
        p["description"] is None for b in as_json.values() for d in b["datasets"].values() for p in d["parameters"]
    )


@pytest.mark.parametrize(
    ("provider", "network"), [("dwd", "observation"), ("dwd", "phenology"), ("noaa", "ghcn"), ("dwd", "mosmix")]
)
def test_the_text_never_keeps_fewer_parameters_than_the_json_of_the_tool(provider: str, network: str) -> None:
    """A change of format is no loss of what a call can ask: the cut text holds at least the JSON's parameters."""
    cov = _discover(provider, network)

    text_cut, _ = fit_coverage(cov, measure=compact_coverage_measure(f"{provider}/{network}"))
    json_cut, _ = fit_coverage(cov)

    assert len(_names(text_cut)) >= len(_names(json_cut))


def test_a_dataset_that_alone_is_over_the_budget_is_cut_to_the_first_of_its_parameters() -> None:
    """The last step: a dataset over the budget is cut to its first parameters that fit; the note says how many."""
    cov = _discover("dwd", "observation", resolutions="daily", datasets="climate_summary")
    held = cov["daily"]["datasets"]["climate_summary"]
    long = "x" * 900
    huge = {
        "daily": {
            "description": None,
            "datasets": {
                "climate_summary": {
                    **held,
                    "parameters": [{**p, "name_original": long + p["name"]} for p in held["parameters"] * 8],
                }
            },
        }
    }

    cut, note = fit_coverage(huge, measure=compact_coverage_measure("dwd/observation"))

    text = compact.coverage_text(cut, network="dwd/observation", note=note)
    assert _compact_size(text) <= ANSWER_BUDGET
    kept = _names(cut)
    assert 0 < len(kept) < len(_names(huge))
    assert note is not None
    assert f"only its first {len(kept):,} parameters are returned" in note
    assert coverage(parse(text))["coverage"] == cut


# --- hostile text --------------------------------------------------------------------------------------------------


def _random_coverage(seed: int) -> dict[str, Any]:
    """Make a coverage with hostile text in every free field: names, units, descriptions, notes, extents."""
    rnd = random.Random(4513_4 + seed)  # noqa: S311 - a seeded test of a format, no secret

    def text() -> str:
        return rnd.choice([*NASTY, "plain text", "© A, B", "Źródłem"])

    def extent() -> dict[str, Any]:
        out: dict[str, Any] = {
            "scope": rnd.choice(["national", "regional", "global"]),
            "continents": rnd.sample(["europe", "asia", "africa"], rnd.randint(1, 3)),
        }
        if rnd.random() < 0.5:
            out["country_codes"] = rnd.sample(["DE", "AT", "CH", "PL"], rnd.randint(1, 3))
        out["bbox"] = [rnd.choice([-12, -3.5, 0.25, 5]), rnd.choice([40, 45.5]), rnd.choice([10, 15.125]), 55]
        return out

    def parameter(index: int) -> dict[str, Any]:
        out: dict[str, Any] = {
            "name": text() if rnd.random() < 0.5 else f"p{index}",
            "name_original": text(),
            "unit_type": rnd.choice(["temperature", text()]),
            "unit": rnd.choice(["degree_celsius", text()]),
            "description": rnd.choice([None, text()]),
            "aggregation": rnd.choice([None, "mean", text()]),
            "timestamp_position": rnd.choice([None, "end"]),
        }
        if rnd.random() < 0.3:
            out["unit_source"] = rnd.choice(["degree_kelvin", text() or "x"])
        if rnd.random() < 0.2:
            out["lead_times"] = rnd.choice([["short"], ["long"], ["short", "long"]])
        return out

    shared = extent()
    cov: dict[str, Any] = {}
    for r in range(rnd.randint(0, 4)):
        resolution = rnd.choice([f"r{r}", text() + str(r)])
        datasets = {}
        for d in range(rnd.randint(0, 4)):
            name = rnd.choice([f"d{d}", text() + str(d), f"d{d}/x", f"d{d}: y"])
            datasets[name] = {
                "description": rnd.choice([None, text()]),
                "parameters": [parameter(i) for i in range(rnd.randint(1, 5))],
                "extent": shared if rnd.random() < 0.7 else extent(),
            }
        cov[resolution] = {"description": rnd.choice([None, None, text()]), "datasets": datasets}
    return cov


@pytest.mark.parametrize("seed", range(60))
def test_a_random_coverage_with_hostile_text_in_every_field_reads_back_exactly(seed: int) -> None:
    """Random names, descriptions, units and extents, a text that is a forged line included: all come back."""
    cov = _random_coverage(seed)
    rnd = random.Random(seed)  # noqa: S311 - a seeded test of a format, no secret
    note = rnd.choice([None, rnd.choice(NASTY)])
    network = rnd.choice(["dwd/observation", *NASTY[:4]])
    expected = {resolution: body for resolution, body in cov.items() if body["datasets"]}
    # a name is told apart by its heading and its first cell; two datasets of one name would be one
    assert len({(r, d) for r, b in cov.items() for d in b["datasets"]}) == sum(len(b["datasets"]) for b in cov.values())

    text, read = _round_trip(cov, network, note)

    assert read["network"] == network
    assert read["note"] == note
    assert read["coverage"] == expected
    assert parse(text).end == f"rows={sum(len(d['parameters']) for b in cov.values() for d in b['datasets'].values())}"
    assert text.splitlines() == text.split("\n")[:-1]


@pytest.mark.parametrize("hostile", NASTY)
def test_no_text_of_an_answer_forges_a_line_of_it(hostile: str) -> None:
    """A name, description, unit, resolution, dataset and note come back as the text they are, and add no line."""
    cov = copy.deepcopy(_discover("dwd", "observation", resolutions="daily", datasets="climate_summary"))
    held = cov["daily"]["datasets"].pop("climate_summary")
    parameters = [
        {**p, "name": f"{hostile}{i}", "name_original": hostile, "description": hostile, "unit": hostile}
        for i, p in enumerate(held["parameters"][:3])
    ]
    cov = {
        f"{hostile}r": {
            "description": hostile,
            "datasets": {f"{hostile}d": {**held, "description": hostile, "parameters": parameters}},
        }
    }

    text, read = _round_trip(cov, hostile or "x", note=hostile or None)

    parsed = parse(text)
    assert read["coverage"] == cov
    assert [t.heading.startswith("dataset ") for t in parsed.tables] == [True]
    # every line that starts a structure is the format's: the first line, the header, one heading and the attributes
    assert sum(1 for line in structural(text) if line.startswith("## ")) == 1
    assert sum(1 for line in structural(text) if line.startswith("# end ")) == 1
    assert len(parsed.header) == len(text.split("\n\n")[0].split("\n")[1:])
    assert text.splitlines() == text.split("\n")[:-1]
