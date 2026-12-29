# Copyright (C) 2018-2025, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The page on the plausibility checks says what the readers do (GH-3676).

`wetterdienst.model.plausibility.COVERAGE` names the networks and datasets each check runs on, and
`docs/data/plausibility/judging.md` has them as a table. Three things are held to one another so that none can drift:
what the values core is told to judge (the tables of `model/judge.py` and `model/plausibility_ranges.py`, and the
rules a provider hands it: `Bound`, `Beside`, `StuckPeriod`), `COVERAGE`, and the table. `range`, `elevation`, `stuck`
and `step` run on every network that has a quantity of their tables; their rows say `*`, every dataset that has one
(GH-3681).
"""

from __future__ import annotations

import ast
import re
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

import wetterdienst
from tests.provider.value_stubs import STUBS
from wetterdienst import Wetterdienst
from wetterdienst.model.judge import FLOORS, RUNS, plan_for
from wetterdienst.model.persistence import rule_for
from wetterdienst.model.plausibility import CALLER_CHECKS, CHECKS, COVERAGE, SOFT_BY_DEFAULT, Plausibility
from wetterdienst.model.rate_of_change import rule_for as step_rule_for
from wetterdienst.model.relations import daylight_for, relations_for
from wetterdienst.model.source_flags import SOURCE_FLAGS

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable

    from wetterdienst.model.metadata import DatasetModel

ROOT = Path(__file__).parent.parent
PAGE = ROOT / "docs" / "data" / "plausibility.md"
#: the second page, with each check's rule and the table of where each runs
JUDGING = PAGE.with_suffix("") / "judging.md"
PROVIDER_DIR = Path(wetterdienst.__file__).parent / "provider"

#: the rule a provider hands the core, and the check it belongs to
_PROVIDER_RULES = {"Bound": "range", "Beside": "consistency", "StuckPeriod": "stuck"}


def _networks() -> list[str]:
    """Give every network of the registry that has values, as `provider/network`."""
    return [
        f"{provider}/{network}"
        for provider, networks in Wetterdienst.registry.items()
        for network in networks
        if not Wetterdienst.is_standalone(provider, network)
    ]


def _datasets_of(network: str, *, has: Callable[[str, DatasetModel], bool]) -> set[str]:
    """Give the datasets (`resolution/dataset`) of a network for which `has(resolution name, dataset)` holds."""
    provider, name = network.split("/")
    metadata = Wetterdienst.resolve(provider, name).metadata
    return {
        f"{resolution.name}/{dataset.name}"
        for resolution in metadata
        for dataset in resolution
        if has(resolution.name, dataset)
    }


def _everywhere(attribute: str) -> dict[str, set[str]]:
    """Give the networks and datasets for which the plan of the core has a bound, a pressure, a run or a jump rule."""
    found = {
        network: _datasets_of(network, has=lambda _, dataset, n=network: bool(getattr(plan_for(n, dataset), attribute)))
        for network in _networks()
    }
    return {network: datasets for network, datasets in found.items() if datasets}


def _declared() -> dict[str, set[str]]:
    """Read which checks the core judges each network with: `{check: {provider/network}}`.

    From the plan of every dataset (the table of ranges, the station pressures), from the tables of the core (the
    constants, the runs, the floors) and from the rules a provider hands it.
    """
    found: dict[str, set[str]] = {check: set() for check in CHECKS}
    found["range"] |= set(_everywhere("ranges"))
    found["elevation"] |= set(_everywhere("pressure"))
    found["stuck"] |= set(_everywhere("persistence")) | set(RUNS)
    found["step"] |= set(_everywhere("steps"))
    found["relations"] |= set(_everywhere("relational"))
    found["floor"] |= set(FLOORS)
    found["source"] |= set(SOURCE_FLAGS)
    for path in sorted(PROVIDER_DIR.rglob("*.py")):
        parts = path.relative_to(PROVIDER_DIR).parts
        if len(parts) < 3:
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            name = getattr(getattr(node, "func", None), "id", None) if isinstance(node, ast.Call) else None
            if name in _PROVIDER_RULES:
                found[_PROVIDER_RULES[name]].add(f"{parts[0]}/{parts[1]}")
    return found


def _stuck_datasets(network: str) -> set[str]:
    """Give the datasets of a network with a run rule of the core or of its provider, which `*` stands for."""
    datasets = set(_everywhere("persistence").get(network, ()))
    if network in RUNS:
        names = RUNS[network][0]
        datasets |= _datasets_of(
            network, has=lambda _, dataset: all(any(p.name == name for p in dataset) for name in names)
        )
    if network == "rmi/observation":
        datasets |= _datasets_of(network, has=lambda _, dataset: any(p.name == "sunshine_duration" for p in dataset))
    return datasets


def _covered(check: str, network: str) -> set[str]:
    """Give the datasets the coverage names for a check and a network, `*` being every dataset that has a quantity."""
    datasets = COVERAGE[check].get(network, ())
    if datasets == ("*",):
        if check == "stuck":
            return _stuck_datasets(network)
        return _everywhere(
            {"range": "ranges", "elevation": "pressure", "step": "steps", "relations": "relational"}[check]
        )[network]
    return set(datasets)


def _table() -> dict[str, dict[str, tuple[str, ...]]]:
    """Read the coverage table of the page: `{check: {network: datasets}}`."""
    text = JUDGING.read_text(encoding="utf-8")
    block = text.split("<!-- coverage:start -->")[1].split("<!-- coverage:end -->")[0]
    table: dict[str, dict[str, tuple[str, ...]]] = {}
    for line in block.splitlines():
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) != 3 or cells[0] in {"check", "---"}:
            continue
        check, network, datasets = (cell.replace("`", "") for cell in cells)
        table.setdefault(check, {})[network] = tuple(dataset.strip() for dataset in datasets.split(","))
    return table


def test_the_table_of_the_page_is_the_coverage_of_the_code() -> None:
    """Every row of the page is a check, a network and the datasets `COVERAGE` names, and none is missing."""
    assert _table() == COVERAGE


def test_the_coverage_is_the_networks_whose_providers_declare_a_rule_of_each_check() -> None:
    """A network is in a check's coverage if and only if a rule of that check is declared in its provider."""
    declared = _declared()
    # the check the caller sets bounds for (`limits`) runs on any network and has no row: the library's tables name none
    assert set(COVERAGE) == set(CHECKS) - set(CALLER_CHECKS)
    for check in COVERAGE:
        assert set(COVERAGE[check]) == declared[check], check


def test_every_dataset_of_the_coverage_exists() -> None:
    """The datasets are `resolution/dataset` of their network, or `*` alone for the generic checks."""
    for check, networks in COVERAGE.items():
        for network, datasets in networks.items():
            if "*" in datasets:
                assert datasets == ("*",), f"{check} {network}: `*` stands for all of them and alone"
                assert check in {"range", "elevation", "stuck", "step", "relations"}, (
                    f"{check} {network}: `*` is for the generic checks"
                )
                continue
            provider, name = network.split("/")
            metadata = Wetterdienst.resolve(provider, name).metadata
            existing = {f"{resolution.name}/{dataset.name}" for resolution in metadata for dataset in resolution}
            assert set(datasets) <= existing, f"{check} {network}: {sorted(set(datasets) - existing)}"
            assert len(datasets) == len(set(datasets)), f"{check} {network}: a dataset is listed twice"


def _stuck_derived(everything: dict[str, tuple[str, ...]]) -> dict[str, set[str]]:
    """Derive the datasets with a run rule: the table of the core (by name and resolution), the road, RMI's sunshine."""
    found: dict[str, set[str]] = {}
    for network in _networks():
        provider, name = network.split("/")
        if Wetterdienst.resolve(provider, name).metadata.kind != "observation":
            continue
        datasets = _datasets_of(network, has=lambda res, dataset: any(rule_for(p.name, res) for p in dataset))
        if network == "dwd/road":
            datasets |= set(everything[network])
        if network == "rmi/observation":
            # the periods of a station are read for the sunshine, a parameter of every resolution of the network
            datasets |= _datasets_of(
                network, has=lambda _, dataset: any(p.name == "sunshine_duration" for p in dataset)
            )
        if datasets:
            found[network] = datasets
    return found


def _step_derived() -> dict[str, set[str]]:
    """Derive the datasets with a jump rule: the table of the core, by canonical name and resolution."""
    found: dict[str, set[str]] = {}
    for network in _networks():
        provider, name = network.split("/")
        if Wetterdienst.resolve(provider, name).metadata.kind != "observation":
            continue
        datasets = _datasets_of(network, has=lambda res, dataset: any(step_rule_for(p.name, res) for p in dataset))
        if datasets:
            found[network] = datasets
    return found


def _relations_derived() -> dict[str, set[str]]:
    """Derive the datasets with a relation: two parameters of one file in the table, or a sunshine duration."""
    found: dict[str, set[str]] = {}
    for network in _networks():
        provider, name = network.split("/")
        if Wetterdienst.resolve(provider, name).metadata.kind != "observation":
            continue
        datasets = _datasets_of(
            network,
            has=lambda res, dataset, n=network: (
                dataset.grouped
                and bool(
                    relations_for({p.name for p in dataset}, res, n) or daylight_for({p.name for p in dataset}, res)
                )
            ),
        )
        if datasets:
            found[network] = datasets
    return found


def _derived() -> dict[str, dict[str, set[str]]]:
    """Derive the datasets of `COVERAGE` from what the core is told and from the metadata of the networks.

    Each is read off the plan the core makes of a dataset (`plan_for`) or off the parameters a provider's rule names,
    so that a dataset that gains a parameter the rule names, or a resolution that gains a bound, shows here. A network
    whose provider hands the core a rule for every dataset it has (the road and SYNOP networks have one each) is held
    to all of them, which is what `COVERAGE` says, and not to a reading of its code.
    """

    def named(dataset: DatasetModel, names: Iterable[str]) -> bool:
        return any(parameter.name in set(names) for parameter in dataset)

    everything = {"dwd/road": ("15_minutes/data",), "meteofrance/synop": ("subdaily/data",)}
    return {
        "range": _everywhere("ranges"),
        "elevation": _everywhere("pressure"),
        "stuck": _stuck_derived(everything),
        "step": _step_derived(),
        "relations": _relations_derived(),
        "consistency": {
            "dwd/road": set(everything["dwd/road"]),
            "meteofrance/observation": _datasets_of(
                "meteofrance/observation",
                has=lambda _, dataset: (
                    named(dataset, ["humidity_relative"]) and named(dataset, ["temperature_dew_point_2m"])
                ),
            ),
            "meteofrance/synop": set(everything["meteofrance/synop"]),
        },
        "floor": {
            "dwd/dmo": _datasets_of("dwd/dmo", has=lambda _, dataset: bool(plan_for("dwd/dmo", dataset).floors)),
            "dwd/mosmix": _datasets_of(
                "dwd/mosmix", has=lambda _, dataset: bool(plan_for("dwd/mosmix", dataset).floors)
            ),
        },
        # the datasets whose plan holds the flags of the source (`SOURCE_FLAGS`), which the reader of each returns
        "source": {
            network: _datasets_of(network, has=lambda _, dataset, n=network: bool(plan_for(n, dataset).source))
            for network in SOURCE_FLAGS
        },
    }


def test_the_datasets_of_the_coverage_follow_the_rules_and_the_metadata() -> None:
    """The datasets of every check and network are those the constants of the reader and the metadata give.

    Held by derivation for every row: the datasets with a parameter that has a bound (`range`) or is a station pressure
    (`elevation`), on every network that has one; the DWD observation datasets with a constant run, those of
    Météo-France with a humidity and a dew point in one file, the DMO datasets with an element that cannot be negative.
    The road and SYNOP networks each have one dataset, which every rule of theirs covers; that is stated, not derived.
    """
    derived = _derived()
    for check, networks in COVERAGE.items():
        assert set(networks) == set(derived[check]), check
        for network in networks:
            assert _covered(check, network) == derived[check][network], f"{check} {network}"


def test_a_stub_names_only_checks_that_run_where_it_reads() -> None:
    """The `verdicts` of a stub are checks the network runs on that dataset: the stubs and the page agree."""
    for stub in STUBS:
        network, dataset = stub.provider.split(" ")[:2]
        for _, _, checks in stub.verdicts:
            for check in checks.split("+"):
                assert dataset in _covered(check, network), f"{stub.provider}: {check} is not covered"


def test_the_modes_the_page_names_are_the_defaults_of_the_option() -> None:
    """`stuck`, `step`, `source` and `relations` are soft by default, as the page and the docs of the option say."""
    soft = {check for check in CHECKS if Plausibility().mode(check) == "soft"}
    assert soft == set(SOFT_BY_DEFAULT) == {"stuck", "source", "step", "relations"}
    text = PAGE.read_text(encoding="utf-8")
    for check in CHECKS:
        row = next(line for line in text.splitlines() if line.startswith(f"| `{check}` | "))
        assert f"| {'**soft**' if check in soft else 'hard'} |" in row, check


@pytest.mark.parametrize("name", ["quality-flags.md", "special_values.md"])
def test_the_pages_on_the_values_link_the_page_on_the_checks(name: str) -> None:
    """The pages a reader of `quality_flags` comes from point to the checks."""
    assert "plausibility.md" in (ROOT / "docs" / "data" / name).read_text(encoding="utf-8")


def test_the_usage_docs_show_the_option() -> None:
    """The Python, command line and REST docs each say how to set the modes, with their own name for it."""
    usage = ROOT / "docs" / "usage"
    assert "Options(plausibility=" in (usage / "python-api" / "read.md").read_text(encoding="utf-8")
    assert "--plausibility-range" in (usage / "cli" / "read.md").read_text(encoding="utf-8")
    assert re.search(r"plausibility_range=soft", (usage / "restapi" / "server.md").read_text(encoding="utf-8"))
    assert "WD_TS_PLAUSIBILITY__" in (usage / "settings.md").read_text(encoding="utf-8")
