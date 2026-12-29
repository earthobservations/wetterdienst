# Copyright (C) 2018-2026, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""The parts of a provider page that the metadata holds, as Markdown (GH-5029, GH-5104).

A page under ``docs/data/provider/`` asks for a part with a directive; ``docs/_gen/generate.py`` writes each to
``.docs-generated/provider/``, which the app's build converts. Nothing generated is committed.

========================  =====================================  ====================================================
directive                 argument                               what it writes
========================  =====================================  ====================================================
``{provider-facts}``      ``provider/network``                   a two-column table: country, kind of data, API key,
                                                                 licence, credit line, request name, resolutions
``{provider-matrix}``     ``provider/network``                   the datasets and the resolutions each is offered in
``{provider-resolution}`` ``provider/network/resolution``        request name, what the resolution says of itself and
                                                                 the table of its datasets, each with its description;
                                                                 a lone dataset is named in the lead instead
``{provider-dataset}``    ``provider/network/resolution/name``   request name, source's name, description and the
                                                                 table of parameters
========================  =====================================  ====================================================

The body of a directive is what the code does not hold, written once, by hand: of ``{provider-facts}`` how to get an API
key; of ``{provider-dataset}`` what a reader needs beyond the description of a parameter (the values it can take), one
``parameter: sentence`` per line, which is written after the description. A part of a description that several parameters
of a dataset share is written once, as a note under the table. The tests read the pages
with the parts written into them (``expand``), so they hold the pages to the metadata as they did the hand-written ones.
"""

from __future__ import annotations

import re
from collections import Counter
from pathlib import Path
from typing import TYPE_CHECKING

from wetterdienst.api import Wetterdienst
from wetterdienst.model.unit import UnitConverter

if TYPE_CHECKING:
    from wetterdienst.model.metadata import DatasetModel, MetadataModel, ResolutionModel

DOCS = Path(__file__).resolve().parents[1]

#: the field of `Auth` (`settings.py`) that holds the key of each network that needs one: `WD_AUTH__<FIELD>`
AUTH_FIELDS = {
    "aemet/observation": "aemet",
    "knmi/observation": "knmi_edr",
    "metno/frost": "metno_frost",
    "metoffice/observation": "ceda",
}

#: the kinds of data in the words of a reader
KINDS = {"observation": "Measurements", "forecast": "Forecasts"}

#: a part of a description, after its first colon, this long and shared by two parameters is written once, under the table
SHARED_LENGTH = 60

NOTE_MARKS = "¹²³⁴⁵⁶⁷⁸⁹"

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
    scope = metadata.extent.scope if metadata.extent else None
    if scope == "national":
        where = f"{metadata.country} (national network)"
    else:
        # the metadata's country is the operator's: it says nothing about where a wider network has its stations
        where = f"{scope or 'unstated'} network, operated from {metadata.country}"
    if metadata.auth:
        if argument not in AUTH_FIELDS:
            msg = f"{{provider-facts}} {argument}: needs a key, and `AUTH_FIELDS` names no setting for it"
            raise RuntimeError(msg)
        key = f"needed, set as `WD_AUTH__{AUTH_FIELDS[argument].upper()}`"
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
        ("Data", KINDS.get(metadata.kind, metadata.kind.capitalize())),
        ("API key", key),
        ("Licence", licence),
        ("Credit line", metadata.attribution or "none stated"),
        ("In a request", f'`provider="{provider}"`, `network="{network}"`'),
        ("Resolutions", resolutions),
    ]
    table = ["| key fact | value |", "| --- | --- |", *(f"| {label} | {value} |" for label, value in rows)]
    return "\n".join(["<!-- facts -->", "", *table, "", "<!-- /facts -->"]) + "\n"


def _link(provider: str, network: str, resolution: str, dataset: str) -> str:
    """Link a resolution's page, at the dataset's heading where the page has one."""
    page = _page(provider, network, resolution)
    if not page.exists():
        return resolution
    anchor = f"#{dataset}" if re.search(rf"^### {dataset}$", page.read_text(encoding="utf8"), re.MULTILINE) else ""
    return f"[{resolution}]({resolution}.md{anchor})"


def matrix(argument: str, body: str) -> str:  # noqa: ARG001
    """Write which dataset is offered in which resolution."""
    provider, network = argument.split("/")
    metadata = _metadata(provider, network)
    # per dataset, the source's names (it may differ from resolution to resolution) and the resolutions
    datasets: dict[str, tuple[dict[str, None], list[str]]] = {}
    for resolution in metadata:
        for dataset in resolution:
            originals, resolutions = datasets.setdefault(dataset.name, ({}, []))
            originals[dataset.name_original] = None
            resolutions.append(resolution.name)
    lines = ["| dataset | resolutions | original name |", "| --- | --- | --- |"]
    for name, (originals, resolutions) in datasets.items():
        links = ", ".join(_link(provider, network, r, name) for r in resolutions)
        lines.append(f"| `{name}` | {links} | {_cell(', '.join(originals))} |")
    return "\n".join(lines) + "\n"


def _resolution(provider: str, network: str, name: str) -> ResolutionModel:
    return next(r for r in _metadata(provider, network) if r.name == name)


def resolution(argument: str, body: str) -> str:  # noqa: ARG001
    """Write what a resolution holds and which datasets it has."""
    provider, network, name = argument.split("/")
    model = _resolution(provider, network, name)
    datasets = list(model)
    if len(datasets) == 1:
        # one dataset is named in the lead, with what it says of itself: a table of one row would say it again
        only = datasets[0]
        out = [" ".join(filter(None, [f"One dataset, `{model.name}/{only.name}`.", only.description]))]
        if model.description:
            out.append(model.description)
        if model.name_original != model.name:
            out.append(f"The source calls this resolution `{model.name_original}`.")
        return "\n\n".join(out) + "\n"
    out = [f"{len(datasets)} datasets. Ask for one as `{model.name}/<dataset>`."]
    if model.description:
        out.append(model.description)
    names = [f"[`{model.name}/{d.name}`](#{d.name})" for d in datasets]
    if any(d.description for d in datasets):
        table = ["| dataset to ask for | what is in it |", "| --- | --- |"]
        table += [f"| {name} | {_cell(d.description or '')} |" for name, d in zip(names, datasets, strict=True)]
    else:
        table = ["| dataset to ask for |", "| --- |", *(f"| {name} |" for name in names)]
    out.append("\n".join(["<!-- dataset-table -->", "", *table, "", "<!-- /dataset-table -->"]))
    if model.name_original != model.name:
        out.append(f"The source calls this resolution `{model.name_original}`.")
    return "\n\n".join(out) + "\n"


def _notes(body: str, dataset: DatasetModel, argument: str) -> dict[str, str]:
    """Read the hand-written sentences of the body, one ``parameter: sentence`` per line."""
    notes = {}
    for line in body.splitlines():
        if not line.strip():
            continue
        name, _, value = line.partition(":")
        if name.strip() in notes:
            msg = f"{{provider-dataset}} {argument}: {name.strip()!r} is given twice"
            raise RuntimeError(msg)
        notes[name.strip()] = value.strip()
    unknown = sorted(set(notes) - {p.name for p in dataset.parameters})
    if unknown:
        msg = f"{{provider-dataset}} {argument}: parameters the dataset does not have: {unknown}"
        raise RuntimeError(msg)
    return notes


def _shared(descriptions: dict[str, str]) -> tuple[dict[str, str], list[str]]:
    """Take what several descriptions say after their first colon out of them, to say it once.

    Only a text that is word for word the same is shared, and not where the colon stands inside a parenthesis. Give the
    descriptions and the notes, each marked in the descriptions it belongs to.
    """
    parts = {name: text.partition(": ") for name, text in descriptions.items()}
    tails = {
        name: tail
        for name, (head, _, tail) in parts.items()
        if len(tail) >= SHARED_LENGTH and head.count("(") == head.count(")")
    }
    notes = [tail for tail, count in Counter(tails.values()).items() if count > 1]
    out = dict(descriptions)
    for mark, note in zip(NOTE_MARKS, notes, strict=False):
        out.update({name: f"{parts[name][0]}.{mark}" for name, tail in tails.items() if tail == note})
    return out, [f"{mark} {note[0].upper()}{note[1:]}" for mark, note in zip(NOTE_MARKS, notes, strict=False)]


def dataset(argument: str, body: str) -> str:
    """Write the request name, the description and the parameters of a dataset."""
    provider, network, resolution_name, name = argument.split("/")
    datasets = list(_resolution(provider, network, resolution_name))
    model = next((d for d in datasets if d.name == name), None)
    if model is None:
        msg = f"{{provider-dataset}} {argument}: {provider}/{network} has no dataset {name!r} at {resolution_name}"
        raise RuntimeError(msg)
    periods = ", ".join(f"`{period.value}`" for period in model.periods)
    out = [
        f"Request name: `{resolution_name}/{model.name}` · the source's name: `{model.name_original}` · "
        f"periods: {periods}"
    ]
    # the lead of the page says it where the resolution has this dataset alone
    if model.description and len(datasets) > 1:
        out.append(model.description)
    notes = _notes(body, model, argument)
    descriptions, shared = _shared({p.name: p.description or "" for p in model.parameters})
    converter = UnitConverter()
    table = ["| name | description | unit | original name |", "| --- | --- | --- | --- |"]
    for parameter in model.parameters:
        unit = converter.get_unit(parameter.unit, parameter.unit_type).symbol
        row = [
            f"{{term}}`{parameter.name}`",
            _cell(" ".join(filter(None, [descriptions[parameter.name], notes.get(parameter.name)]))),
            # a quantity without a unit leaves the cell empty
            "" if unit == "-" else unit,
            _cell(parameter.name_original),
        ]
        table.append(f"| {' | '.join(row)} |")
    out.append("\n".join(["<!-- parameter-table -->", "", *table, "", "<!-- /parameter-table -->"]))
    out.extend(_cell(note) for note in shared)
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
