# Copyright (C) 2018-2026, earthobservations developers.
# Distributed under the MIT License. See LICENSE for more info.
"""Hold the variants of each example of the documentation to the same request (GH-5029).

A block between `<!-- tabs -->` and `<!-- /tabs -->` shows one question in Python, on the command line, over REST and as
an MCP call. This reads what each variant asks for and compares: the provider, the network, the parameters, the stations
and the time window. Other arguments may differ (a format, a rank the library needs written out). The form of a block
itself is held by the build of the pages (`app/modules/docs/convert.ts`).

The start page is held here too: its result to the REST API, and its count of providers to the registry.
"""

import ast
import json
import re
import shlex
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

import pytest

from wetterdienst.api import Wetterdienst

ROOT = Path(__file__).parent.parent
DOCS = ROOT / "docs"

_BLOCK = re.compile(r"^<!-- tabs -->\n(.*?)^<!-- /tabs -->$", re.MULTILINE | re.DOTALL)
_LABEL = re.compile(r"^\*\*(Python|Command line|REST|MCP)\*\*$", re.MULTILINE)
_FENCE = re.compile(r"^(`{3,})([^\n`]*)\n(.*?)^\1[ \t]*$", re.MULTILINE | re.DOTALL)
_OPTIONS = re.compile(r"\A(?:---\n.*?\n---\n|(?::\w+:.*\n)+)", re.DOTALL)

#: what two variants must agree on, where both say it
_STATIONS = ("stations", "name", "wmo_id", "station", "latitude", "longitude")
#: what a question that reads no station asks for, where two variants say it
_OF_THE_OTHER_ROUTES = (
    "parameter",
    "limit",
    "resolutions",
    "datasets",
    "distance",
    "duration",
    "return_period",
    "track",
)
#: what picks, groups or reduces the values
_OPTIONS_OF_VALUES = ("aggregate", "by", "filter", "sort", "first")


def _blocks() -> list[tuple[str, dict[str, str]]]:
    """Give each block of the pages: where it is, and the text of each of its variants."""
    found = []
    for page in sorted(DOCS.rglob("*.md")):
        if page.parent.name == "contribution":
            continue
        for number, block in enumerate(_BLOCK.findall(page.read_text(encoding="utf8"))):
            parts = _LABEL.split(block)[1:]
            found.append(
                (f"{page.relative_to(ROOT).as_posix()}#{number}", dict(zip(parts[::2], parts[1::2], strict=True)))
            )
    return found


BLOCKS = _blocks()


def _code(text: str, *languages: str) -> list[str]:
    return [
        _OPTIONS.sub("", body, count=1)
        for _, info, body in _FENCE.findall(text)
        if info.strip().removeprefix("{code-cell}").strip() in languages
    ]


def _asked(values: dict) -> dict[str, str]:
    """Keep of a request what the variants are compared by, each in one form."""
    asked = {}
    for key in ("provider", "network", "periods", *_STATIONS, *_OPTIONS_OF_VALUES, *_OF_THE_OTHER_ROUTES):
        if values.get(key) is not None:
            value = values[key]
            asked[key] = ",".join(value) if isinstance(value, list) else str(value)
            # `False` in Python and MCP is `false` in REST and on the command line
            if asked[key] in ("True", "False"):
                asked[key] = asked[key].lower()
    parameters = values.get("parameters")
    if parameters:
        asked["parameters"] = ",".join(parameters) if isinstance(parameters, list) else parameters
    start, end = values.get("start"), values.get("end")
    timestamp = values.get("timestamp") or (f"{start}/{end}" if start and end else None)
    if timestamp:
        first, _, last = timestamp.partition("/")
        asked["timestamp"] = first if first == last else timestamp
    return asked


def _words_of_a_reading(name: str, node: ast.Call) -> dict:
    """Give what a call that reads the values says: the point, or what picks and reduces the values."""
    words = {word.arg: ast.literal_eval(word.value) for word in node.keywords}
    if "latlon" in words:
        words["latitude"], words["longitude"] = words.pop("latlon")
    if name == "statistics":
        words["aggregate"] = ast.literal_eval(node.args[0])
    return {key: word for key, word in words.items() if key in ("latitude", "longitude", *_OPTIONS_OF_VALUES)}


def _words_of_a_catalogue(name: str, node: ast.Call) -> dict:
    """Give what a call that reads no station's values asks for: a catalogue, the runs of a station or a network."""
    if name == "available_issues":
        return {"station": ast.literal_eval(node.args[0])}
    if name == "resolve":
        return dict(zip(("provider", "network"), (ast.literal_eval(a) for a in node.args), strict=True))
    return {word.arg: ast.literal_eval(word.value) for word in node.keywords}


#: the calls of a block that make no request object, with what reads their words
_NO_REQUEST_CALLS = {
    **dict.fromkeys(("available_issues", "discover", "get_glossary", "resolve"), _words_of_a_catalogue),
    **dict.fromkeys(("interpolate", "summarize", "statistics", "all", "filter_by_rank"), _words_of_a_reading),
}


def _words_of_a_subscript(node: ast.AST) -> dict:
    """Give the provider of `Wetterdienst.discover()["dwd"]`, which is how the Python of a block names one."""
    if isinstance(node, ast.Subscript) and getattr(getattr(node.value, "func", None), "attr", "") == "discover":
        return {"provider": ast.literal_eval(node.slice)}
    return {}


def _python_requests(text: str) -> list[dict[str, str]]:
    values: dict = {}
    for code in _code(text, "python", ""):
        for node in ast.walk(ast.parse(code)):
            values |= _words_of_a_subscript(node)
            if isinstance(node, ast.ImportFrom) and node.module and node.module.startswith("wetterdienst.provider."):
                values["provider"], values["network"] = node.module.split(".")[2:4]
            if not isinstance(node, ast.Call):
                continue
            name = getattr(node.func, "attr", getattr(node.func, "id", ""))
            if name in _NO_REQUEST_CALLS:
                values |= _NO_REQUEST_CALLS[name](name, node)
                continue
            if not (
                name.endswith("Request") or name in ("filter_by_station_id", "filter_by_name", "find_stations_by_id")
            ):
                continue
            words = {word.arg: ast.literal_eval(word.value) for word in node.keywords}
            arguments = [ast.literal_eval(argument) for argument in node.args]
            if name == "filter_by_station_id":
                values["stations"] = arguments[0] if arguments else words["station_id"]
            elif name == "filter_by_name":
                values["name"] = arguments[0] if arguments else words["name"]
            else:
                # a list also of one entry, each written as REST takes it (`docs/contribution/documentation.md`)
                if "parameters" in words:
                    parameters = words["parameters"]
                    assert isinstance(parameters, list), f"parameters is no list: {parameters!r}"
                    assert all(isinstance(p, str) for p in parameters), f"an entry is no string: {parameters!r}"
                values |= words
    return [_asked(values)]


def _command_requests(text: str) -> list[dict[str, str]]:
    requests = []
    for code in _code(text, "bash"):
        for line in code.replace("\\\n", " ").splitlines():
            words = shlex.split(line, comments=True)
            if words[:1] != ["wetterdienst"] or words[1:2] == ["restapi"]:
                continue
            values = {}
            for position, word in enumerate(words):
                if word.startswith("--"):
                    key, given, value = word[2:].partition("=")
                    values[key.replace("-", "_")] = value if given else words[position + 1]
            requests.append(_asked(values))
    return requests


def _rest_requests(text: str) -> list[dict[str, str]]:
    requests = []
    for code in _code(text, "bash"):
        for line in code.replace("\\\n", " ").splitlines():
            words = shlex.split(line, comments=True)
            if words[:1] == ["curl"]:
                (url,) = (word for word in words if "://" in word)
                query = parse_qsl(urlsplit(url).query)
                query += [pair for at, word in enumerate(words) if word == "-d" for pair in parse_qsl(words[at + 1])]
            elif words[:1] == ["http"]:
                query = [tuple(word.split("==", 1)) for word in words if "==" in word]
            else:
                continue
            requests.append(_asked(dict(query)))
    return requests


def _tool_requests(text: str) -> list[dict[str, str]]:
    return [_asked(json.loads(code)) for code in _code(text, "json")]


_READERS = {
    "Python": _python_requests,
    "Command line": _command_requests,
    "REST": _rest_requests,
    "MCP": _tool_requests,
}


def test_there_are_blocks_to_compare() -> None:
    """Test that the pages have the blocks this module is for, so that it does not pass on none."""
    assert len(BLOCKS) >= 3


@pytest.mark.parametrize("variants", [block for _, block in BLOCKS], ids=[where for where, _ in BLOCKS])
def test_the_variants_of_a_block_ask_for_the_same(variants: dict[str, str]) -> None:
    """Test that each variant asks for something, and that no two differ in what they both say."""
    asked = {}
    for label, text in variants.items():
        requests = _READERS[label](text)
        assert requests, f"no request found in the variant {label}"
        assert all(requests), f"a request of {label} says nothing that can be compared"
        asked[label] = requests
    said: dict[str, dict[str, str]] = {}
    for label, requests in asked.items():
        for request in requests:
            for key, value in request.items():
                # the list of a station's metadata before its values asks for the whole dataset
                if key == "parameters" and len(value.split("/")) == 2 and len(requests) > 1:
                    continue
                said.setdefault(key, {})[f"{label}: {value}"] = value
    for key, values in said.items():
        assert len(set(values.values())) == 1, f"the variants differ in {key}: {sorted(values)}"
    # one variant names its stations and its parameters, so must every other
    for label, requests in asked.items():
        keys = set().union(*requests)
        assert "parameters" in keys or "parameters" not in said, f"{label} names no parameters"
        assert keys & set(_STATIONS) or not set(said) & set(_STATIONS), f"{label} names no station"
        assert keys & {"timestamp", "periods"} or not set(said) & {"timestamp", "periods"}, f"{label} names no window"


def test_a_variant_that_asks_for_something_else_is_found() -> None:
    """Test that the comparison sees a difference, in each way a variant is written."""
    command = "```bash\nwetterdienst values --provider=dwd --stations 05779 --timestamp=2002-08-11/2002-08-13\n```"
    python = '```python\nrequest.filter_by_station_id("1048")\n```'
    assert _command_requests(command) == [
        {"provider": "dwd", "stations": "05779", "timestamp": "2002-08-11/2002-08-13"},
    ]
    with pytest.raises(AssertionError, match="differ in stations"):
        test_the_variants_of_a_block_ask_for_the_same({"Command line": command, "Python": python})


@pytest.mark.parametrize(
    ("parameters", "message"),
    [('"daily/kl"', "parameters is no list"), ('[("daily", "kl")]', "an entry is no string")],
)
def test_a_python_variant_writes_its_parameters_as_a_list_of_strings(parameters: str, message: str) -> None:
    """Test that a bare string, or a tuple, is refused in the Python of a block."""
    with pytest.raises(AssertionError, match=message):
        _python_requests(f"```python\nDwdObservationRequest(parameters={parameters})\n```")


def test_the_start_page_counts_the_providers_there_are() -> None:
    """Test that the number of national services the start page and the README state is the registry's."""
    for page in (DOCS / "index.md", ROOT / "README.md"):
        stated = re.search(r"from (\d+) national", page.read_text(encoding="utf8"))
        assert stated, f"{page.name} states no number"
        assert int(stated[1]) == len(Wetterdienst.registry), page.name


@pytest.mark.remote
def test_the_result_of_the_start_page_is_what_the_request_answers() -> None:
    """Test that the table under the tabs of the start page holds the values the request gives."""
    from wetterdienst.provider.dwd.observation import DwdObservationRequest  # noqa: PLC0415

    table = dict(re.findall(r"^\| (\d{4}-\d{2}-\d{2}) \| ([\d.]+) \|$", (DOCS / "index.md").read_text(), re.MULTILINE))
    request = DwdObservationRequest(
        parameters="daily/climate_summary/precipitation_amount",
        start="2002-08-11",
        end="2002-08-13",
    )
    frame = request.filter_by_station_id("05779").values().all().df
    given = {f"{row['timestamp']:%Y-%m-%d}": str(row["value"]) for row in frame.iter_rows(named=True)}
    assert table == given
