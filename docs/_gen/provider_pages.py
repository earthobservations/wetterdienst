# Copyright (C) 2018-2026, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The parts of a provider page that the metadata holds, as Markdown (GH-5029, GH-5104).

A page under ``docs/data/provider/`` asks for a part with a directive; ``docs/_gen/generate.py`` writes each to
``.docs-generated/provider/``, which the app's build converts. Nothing generated is committed.

========================  =====================================  ====================================================
directive                 argument                               what it writes
========================  =====================================  ====================================================
``{provider-facts}``      ``provider/network``                   country, kind of data, API key, licence, credit line,
                                                                 request name, resolutions
``{provider-matrix}``     ``provider/network``                   the datasets and the resolutions each is offered in
``{provider-resolution}`` ``provider/network/resolution``        request name, what the resolution says of itself and
                                                                 the table of its datasets
``{provider-dataset}``    ``provider/network/resolution/name``   request name, source's name, description and the
                                                                 table of parameters
========================  =====================================  ====================================================

The body of a directive is what the code does not hold, written once, by hand: of ``{provider-facts}`` how to get an API
key; of ``{provider-dataset}`` the bounds of parameters, one ``parameter: bounds`` per line. The tests read the pages
with the parts written into them (``expand``), so they hold the pages to the metadata as they did the hand-written ones.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import TYPE_CHECKING

from wetterdienst.api import Wetterdienst
from wetterdienst.model.unit import UnitConverter

if TYPE_CHECKING:
    from wetterdienst.model.metadata import DatasetModel, MetadataModel, ResolutionModel

DOCS = Path(__file__).resolve().parents[1]

DIRECTIVE = re.compile(
    r"^```\{(provider-(?:facts|matrix|resolution|dataset))\} ([a-z0-9_/]+)\n(.*?)^```$", re.MULTILINE | re.DOTALL
)


def file_name(name: str, argument: str) -> str:
    """Name the generated file of a directive (the app's build reads it by this name)."""
    return f"{name}--{argument.replace('/', '--')}.md"


def _cell(value: str) -> str:
    """Write a text of the metadata as one cell."""
    return " ".join(value.split()).replace("|", "\\|")


def _metadata(provider: str, network: str) -> MetadataModel:
    return Wetterdienst.resolve(provider, network).metadata


def _page(provider: str, network: str, resolution: str) -> Path:
    return DOCS / "data" / "provider" / provider / network / f"{resolution}.md"


def facts(argument: str, body: str) -> str:
    """Write the key facts of a network."""
    provider, network = argument.split("/")
    metadata = _metadata(provider, network)
    extent = metadata.extent
    where = f"{metadata.country} ({extent.scope} network)" if extent else metadata.country
    if metadata.auth:
        key = f"needed, set as `WD_AUTH__{provider.upper()}_{network.upper()}`"
        if body.strip():
            key += f". {' '.join(body.split())}"
    else:
        key = "not needed"
    licence = "none stated by the provider"
    if metadata.license:
        licence = f"[{metadata.license.spdx_id or metadata.license.name}]({metadata.license.url})"
    resolutions = ", ".join(
        f"[{resolution.name}]({resolution.name}.md)"
        if _page(provider, network, resolution.name).exists()
        else resolution.name
        for resolution in metadata
    )
    rows = [
        ("Country", where),
        ("Data", metadata.kind),
        ("API key", key),
        ("Licence", licence),
        ("Credit line", metadata.attribution or "none stated"),
        ("In a request", f'`provider="{provider}"`, `network="{network}"`'),
        ("Resolutions", resolutions),
        ("First and last data", "per station, in the station list (`start_timestamp`, `end_timestamp`)"),
    ]
    return "\n".join(f"- **{label}:** {value}" for label, value in rows) + "\n"


def matrix(argument: str, body: str) -> str:  # noqa: ARG001
    """Write which dataset is offered in which resolution."""
    provider, network = argument.split("/")
    metadata = _metadata(provider, network)
    datasets: dict[str, tuple[str, list[str]]] = {}
    for resolution in metadata:
        for dataset in resolution:
            datasets.setdefault(dataset.name, (dataset.name_original, []))[1].append(resolution.name)
    lines = ["| dataset | resolutions | original name |", "| --- | --- | --- |"]
    for name, (original, resolutions) in datasets.items():
        links = ", ".join(
            f"[{r}]({r}.md#{name})" if _page(provider, network, r).exists() else r for r in resolutions
        )
        lines.append(f"| `{name}` | {links} | {_cell(original)} |")
    return "\n".join(lines) + "\n"


def _resolution(provider: str, network: str, name: str) -> ResolutionModel:
    return next(r for r in _metadata(provider, network) if r.name == name)


def resolution(argument: str, body: str) -> str:  # noqa: ARG001
    """Write what a resolution holds and which datasets it has."""
    provider, network, name = argument.split("/")
    model = _resolution(provider, network, name)
    datasets = list(model)
    count = "1 dataset" if len(datasets) == 1 else f"{len(datasets)} datasets"
    out = [f"{count}. Ask for one as `{model.name}/<dataset>`."]
    if model.description:
        out.append(model.description)
    table = ["| dataset to ask for | parameters |", "| --- | --- |"]
    table += [f"| [`{model.name}/{d.name}`](#{d.name}) | {len(d.parameters)} |" for d in datasets]
    out.append("\n".join(table))
    if model.name_original != model.name:
        out.append(f"The source calls this resolution `{model.name_original}`.")
    return "\n\n".join(out) + "\n"


def _bounds(body: str, dataset: DatasetModel, argument: str) -> dict[str, str]:
    """Read the hand-written bounds of the body, one ``parameter: bounds`` per line."""
    bounds = {}
    for line in body.splitlines():
        if not line.strip():
            continue
        name, _, value = line.partition(":")
        bounds[name.strip()] = value.strip()
    unknown = sorted(set(bounds) - {p.name for p in dataset.parameters})
    if unknown:
        msg = f"{{provider-dataset}} {argument}: bounds of parameters the dataset does not have: {unknown}"
        raise RuntimeError(msg)
    return bounds


def dataset(argument: str, body: str) -> str:
    """Write the request name, the description and the parameters of a dataset."""
    provider, network, resolution_name, name = argument.split("/")
    model = next((d for d in _resolution(provider, network, resolution_name) if d.name == name), None)
    if model is None:
        msg = f"{{provider-dataset}} {argument}: {provider}/{network} has no dataset {name!r} at {resolution_name}"
        raise RuntimeError(msg)
    periods = ", ".join(f"`{period.value}`" for period in model.periods)
    out = [
        f"Request name: `{resolution_name}/{model.name}` · the source's name: `{model.name_original}` · "
        f"periods: {periods}"
    ]
    if model.description:
        out.append(model.description)
    bounds = _bounds(body, model, argument)
    converter = UnitConverter()
    header = ["name", "description", "unit", "original name"] + (["constraints"] if bounds else [])
    table = [f"| {' | '.join(header)} |", f"| {' | '.join('---' for _ in header)} |"]
    for parameter in model.parameters:
        row = [
            f"{{term}}`{parameter.name}`",
            _cell(parameter.description or "-"),
            converter.get_unit(parameter.unit, parameter.unit_type).symbol,
            _cell(parameter.name_original),
        ]
        if bounds:
            row.append(bounds.get(parameter.name, "-"))
        table.append(f"| {' | '.join(row)} |")
    out.append("\n".join(["<!-- parameter-table -->", "", *table, "", "<!-- /parameter-table -->"]))
    return "\n\n".join(out) + "\n"


_WRITERS = {
    "provider-facts": facts,
    "provider-matrix": matrix,
    "provider-resolution": resolution,
    "provider-dataset": dataset,
}


def render(name: str, argument: str, body: str = "") -> str:
    """Write the Markdown a directive stands for."""
    return _WRITERS[name](argument, body)


def expand(text: str) -> str:
    """Give the text of a page with each provider directive replaced by what it stands for."""
    return DIRECTIVE.sub(lambda match: render(match[1], match[2], match[3]), text)


def write_provider_parts(docs: Path, out: Path) -> list[str]:
    """Write a file for each provider directive of the pages under ``docs``; give the file names."""
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("*.md"):
        old.unlink()
    written = []
    for path in sorted((docs / "data" / "provider").rglob("*.md")):
        for match in DIRECTIVE.finditer(path.read_text(encoding="utf8")):
            file = file_name(match[1], match[2])
            if file in written:
                msg = f"{path}: {{{match[1]}}} {match[2]} is asked for twice"
                raise RuntimeError(msg)
            (out / file).write_text(render(match[1], match[2], match[3]), encoding="utf8")
            written.append(file)
    return written
